"""Workflow summary and optional HTTPS webhook notifications for Facebook publishing."""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from publishing_ledger import LEDGER_PATH, ist_now, load_ledger


def latest_facebook_entry(ledger: dict[str, Any]) -> dict[str, Any] | None:
    """Return the most recently updated Facebook attempt from the ledger."""
    items = ledger.get("items")
    if not isinstance(items, dict):
        return None

    latest: dict[str, Any] | None = None
    latest_ts = ""
    for item in items.values():
        if not isinstance(item, dict):
            continue
        fb = (item.get("platforms") or {}).get("facebook")
        if not isinstance(fb, dict):
            continue
        ts = str(fb.get("updated_at") or fb.get("claimed_at") or item.get("generated_at") or "")
        if latest is None or ts >= latest_ts:
            latest_ts = ts
            latest = {
                "source_topic": item.get("source_topic", "Untitled content"),
                **fb,
            }
    return latest


def count_unresolved_entries(ledger: dict[str, Any]) -> int:
    """Count Facebook entries stuck in `unknown` or `in_progress` status."""
    count = 0
    items = ledger.get("items")
    if not isinstance(items, dict):
        return 0
    for item in items.values():
        if not isinstance(item, dict):
            continue
        fb = (item.get("platforms") or {}).get("facebook")
        if isinstance(fb, dict) and str(fb.get("status") or "").lower() in {"unknown", "in_progress"}:
            count += 1
    return count


def format_status_summary(
    ledger: dict[str, Any],
    *,
    heading: str,
    run_url: str | None = None,
) -> str:
    """Format a concise status summary for GitHub step summaries and webhooks."""
    lines = [heading, ""]
    entry = latest_facebook_entry(ledger)
    if not entry:
        lines.append("Facebook Page: no publishing attempt recorded")
    else:
        topic = str(entry.get("source_topic") or "Untitled content").replace("\n", " ").strip()
        status = str(entry.get("status") or "unknown").upper()
        lines.append(f"Facebook Page: {status} — {topic[:180]}")
        if entry.get("external_id"):
            lines.append(f"  Post ID: {entry['external_id']}")
        if entry.get("permalink"):
            lines.append(f"  Permalink: {entry['permalink']}")
        if entry.get("updated_at"):
            lines.append(f"  Last status update: {entry['updated_at']}")
        if entry.get("error"):
            lines.append(f"  Error: {str(entry['error'])[:300]}")

    unresolved = count_unresolved_entries(ledger)
    if unresolved:
        lines.extend([
            "",
            f"Attention: {unresolved} ledger attempt(s) are in UNKNOWN or IN_PROGRESS status and need manual verification.",
        ])

    today = ist_now().date().isoformat()
    schedule = ledger.get("schedule") if isinstance(ledger.get("schedule"), dict) else {}
    slot_bits = []
    for slot in ("am", "pm"):
        value = schedule.get(f"{today}:{slot}")
        status = str(value.get("status") or "pending").upper() if isinstance(value, dict) else "PENDING"
        slot_bits.append(f"{slot}={status}")
    lines.extend(["", f"Today's IST slots: {' | '.join(slot_bits)}"])

    if run_url:
        lines.extend(["", f"Workflow run: {run_url}"])
    return "\n".join(lines)


def write_github_step_summary(markdown: str) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "").strip()
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write(markdown.rstrip() + "\n")


def send_webhook(
    message: str,
    *,
    event: str,
    webhook_url: str | None = None,
    timeout: int = 15,
) -> bool:
    """Send an HTTPS JSON webhook compatible with Slack, Discord, or generic receivers."""
    target = (webhook_url or os.environ.get("PUBLISHING_ALERT_WEBHOOK_URL", "")).strip()
    if not target:
        print(
            "PUBLISHING_ALERT_WEBHOOK_URL is not configured; "
            "status is available in the GitHub Actions job summary only."
        )
        return False

    parsed = urllib.parse.urlsplit(target)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Webhook URL must be an absolute HTTPS URL without embedded credentials.")

    host = (parsed.hostname or "").lower()
    if host.endswith("slack.com"):
        payload: dict[str, Any] = {"text": message[:1800]}
    elif host in {"discord.com", "www.discord.com", "discordapp.com", "www.discordapp.com"}:
        payload = {"content": message[:1800]}
    else:
        payload = {
            "text": message[:1800],
            "content": message[:1800],
            "message": message[:1800],
            "event": event,
            "repository": os.environ.get("GITHUB_REPOSITORY", ""),
            "run_url": os.environ.get("GITHUB_RUN_URL", ""),
        }

    request = urllib.request.Request(
        target,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "facebook-automation-cloud/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            if status < 200 or status >= 300:
                raise RuntimeError(f"Webhook returned HTTP status {status}.")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Webhook returned HTTP status {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Webhook delivery failed ({type(exc).__name__}).") from exc

    print(f"Publishing notification delivered (HTTP {status}).")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Create GitHub Actions summaries and alerts.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--daily-summary", action="store_true")
    group.add_argument("--failure-alert", action="store_true")
    group.add_argument("--run-summary", action="store_true")
    args = parser.parse_args()

    try:
        run_url = os.environ.get("GITHUB_RUN_URL")
        ledger = load_ledger(LEDGER_PATH)
        if args.failure_alert:
            heading = "Facebook publishing workflow failure"
            event = "publishing_failure"
        elif args.run_summary:
            heading = "Facebook publishing run status"
            event = "publishing_run_summary"
        else:
            heading = "Daily Facebook publishing summary"
            event = "publishing_daily_summary"

        message = format_status_summary(ledger, heading=heading, run_url=run_url)
        write_github_step_summary("## " + message.replace("\n", "\n\n"))
        print(message)
        if args.run_summary:
            return 0
        send_webhook(message, event=event)
        return 0
    except Exception as exc:
        print(f"ERROR: Could not create/send notification ({type(exc).__name__}): {str(exc)[:300]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
