"""Durable, idempotent publishing ledger for Facebook Page automation.

Records claims and outcomes before and after every Meta Graph API write request
so scheduled retries or duplicate triggers never double-post the same content.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LEDGER_PATH = ROOT / "data" / "publishing" / "publishing_ledger.json"
PLATFORMS = ("facebook",)
BLOCKING_STATUSES = {"in_progress", "submitted", "succeeded", "unknown"}
VALID_OUTCOME_STATUSES = {"pending", "in_progress", "submitted", "succeeded", "unknown", "failed"}
VALID_SLOTS = ("am", "pm")
IST_TZ = timezone(timedelta(hours=5, minutes=30))
SLOT_RETENTION_DAYS = 60


def utc_now() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def ist_now() -> datetime:
    """Return the current time in India Standard Time (UTC+05:30)."""
    return datetime.now(IST_TZ)


def normalize_slot(slot: str | None, now: datetime | None = None) -> str:
    """Return a validated `am`/`pm` slot, deriving it from IST time when unset or 'auto'."""
    value = (slot or "").strip().lower()
    if value in VALID_SLOTS:
        return value
    if value not in {"", "auto"}:
        raise ValueError(f"PUBLISH_SLOT must be 'am', 'pm', or 'auto'; got {slot!r}.")
    moment = (now or datetime.now(timezone.utc)).astimezone(IST_TZ)
    return "am" if moment.hour < 12 else "pm"


def slot_id(slot: str | None = None, now: datetime | None = None) -> str:
    """Return the idempotency key for a publish slot, e.g. `2026-12-13:am`."""
    resolved_slot = normalize_slot(slot, now)
    moment = (now or datetime.now(timezone.utc)).astimezone(IST_TZ)
    return f"{moment.date().isoformat()}:{resolved_slot}"


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def content_fingerprint(package: dict[str, Any]) -> str:
    """Hash Facebook copy fields, excluding volatile timestamps and local file paths."""
    facebook = package.get("facebook")
    if not isinstance(facebook, dict):
        raise ValueError("Content package must include a 'facebook' object.")

    payload = {
        "platform": "facebook",
        "content": {
            "caption": facebook.get("caption"),
            "hashtags": facebook.get("hashtags"),
            "slides": facebook.get("slides"),
            "hook": facebook.get("hook"),
            "body": facebook.get("body"),
            "cta": facebook.get("cta"),
            "card_headline": facebook.get("card_headline"),
            "card_subtext": facebook.get("card_subtext"),
        },
    }
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def empty_ledger() -> dict[str, Any]:
    """Return a clean version-1 ledger structure."""
    return {"version": 1, "updated_at": utc_now(), "items": {}}


def load_ledger(path: Path = LEDGER_PATH) -> dict[str, Any]:
    """Load and validate the publishing ledger JSON file."""
    if not path.exists():
        return empty_ledger()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Publishing ledger is unreadable; refusing to publish.") from exc
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("items"), dict):
        raise ValueError("Publishing ledger has an unsupported or invalid structure.")
    return data


def save_ledger(ledger: dict[str, Any], path: Path = LEDGER_PATH) -> None:
    """Atomically write the publishing ledger to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    ledger["updated_at"] = utc_now()
    content = json.dumps(ledger, ensure_ascii=False, indent=2) + "\n"
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def get_or_create_item(ledger: dict[str, Any], package: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Find or initialize the ledger record for a generated content package."""
    fingerprint = content_fingerprint(package)
    items = ledger.setdefault("items", {})
    source_topic = package.get("source_topic")
    source_title = source_topic.get("title", "") if isinstance(source_topic, dict) else ""

    item = items.setdefault(
        fingerprint,
        {
            "content_fingerprint": fingerprint,
            "source_topic": str(source_title),
            "generated_at": package.get("generated_at"),
            "platforms": {
                "facebook": {"status": "pending", "attempts": 0},
            },
        },
    )
    if not isinstance(item.get("platforms"), dict):
        raise ValueError(f"Ledger item {fingerprint} has an invalid platforms mapping.")
    item["platforms"].setdefault("facebook", {"status": "pending", "attempts": 0})
    return fingerprint, item


def publish_readiness(ledger: dict[str, Any], package: dict[str, Any]) -> tuple[bool, str, str]:
    """Check whether the package's Facebook post may be published now."""
    fingerprint = content_fingerprint(package)
    item = ledger.get("items", {}).get(fingerprint)
    if not isinstance(item, dict):
        return True, "pending", fingerprint

    platforms = item.get("platforms")
    if not isinstance(platforms, dict):
        return False, "invalid", fingerprint

    fb_entry = platforms.get("facebook")
    if not isinstance(fb_entry, dict):
        return True, "pending", fingerprint

    status = str(fb_entry.get("status") or "pending").lower()
    if status in BLOCKING_STATUSES:
        return False, status, fingerprint
    if status in {"pending", "failed"}:
        return True, status, fingerprint
    return False, status, fingerprint


def claim_facebook(
    ledger: dict[str, Any],
    package: dict[str, Any],
    *,
    run_url: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Transition the Facebook entry to `in_progress` before calling Meta Graph API."""
    allowed, status, fingerprint = publish_readiness(ledger, package)
    if not allowed:
        raise RuntimeError(
            f"Cannot claim Facebook publishing for fingerprint {fingerprint[:12]}: status is '{status}'."
        )

    _, item = get_or_create_item(ledger, package)
    fb_entry = item["platforms"]["facebook"]
    attempts = int(fb_entry.get("attempts") or 0) + 1
    now = utc_now()
    fb_entry["status"] = "in_progress"
    fb_entry["attempts"] = attempts
    fb_entry["claimed_at"] = now
    fb_entry["updated_at"] = now
    fb_entry.pop("error", None)
    if run_url:
        fb_entry["run_url"] = str(run_url)
    return fingerprint, fb_entry


def record_outcome(
    ledger: dict[str, Any],
    fingerprint: str,
    *,
    status: str,
    external_id: str | None = None,
    photo_id: str | None = None,
    permalink: str | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    """Record the outcome of a Facebook Graph API publishing attempt."""
    normalized = status.strip().lower()
    if normalized not in VALID_OUTCOME_STATUSES:
        raise ValueError(f"Unsupported outcome status: {status}")

    items = ledger.get("items", {})
    item = items.get(fingerprint)
    if not isinstance(item, dict):
        raise KeyError(f"Ledger item {fingerprint} does not exist.")
    platforms = item.setdefault("platforms", {})
    fb_entry = platforms.setdefault("facebook", {"status": "pending", "attempts": 0})

    now = utc_now()
    fb_entry["status"] = normalized
    fb_entry["updated_at"] = now
    if external_id:
        fb_entry["external_id"] = str(external_id)
    if photo_id:
        fb_entry["photo_id"] = str(photo_id)
    if permalink:
        fb_entry["permalink"] = str(permalink)
    if error:
        fb_entry["error"] = " ".join(str(error).split())[:500]
    elif normalized in {"submitted", "succeeded"}:
        fb_entry.pop("error", None)
    return fb_entry


def recent_topic_titles(ledger: dict[str, Any]) -> set[str]:
    """Return lowercased topic titles recorded in the ledger for deduplication."""
    titles: set[str] = set()
    items = ledger.get("items")
    if not isinstance(items, dict):
        return titles
    for item in items.values():
        if not isinstance(item, dict):
            continue
        title = item.get("source_topic")
        if isinstance(title, str) and title.strip():
            titles.add(" ".join(title.strip().lower().split()))
    return titles


def _schedule_map(ledger: dict[str, Any]) -> dict[str, Any]:
    schedule = ledger.get("schedule")
    if not isinstance(schedule, dict):
        schedule = {}
        ledger["schedule"] = schedule
    return schedule


def prune_slots(ledger: dict[str, Any], *, keep_days: int = SLOT_RETENTION_DAYS, now: datetime | None = None) -> int:
    """Drop slot claims older than `keep_days`; return the number removed."""
    schedule = _schedule_map(ledger)
    cutoff = ((now or datetime.now(timezone.utc)).astimezone(IST_TZ).date() - timedelta(days=keep_days)).isoformat()
    stale = [
        key
        for key in schedule
        if isinstance(key, str) and ":" in key and key.split(":", 1)[0] < cutoff
    ]
    for key in stale:
        schedule.pop(key, None)
    return len(stale)


def slot_publish_readiness(
    ledger: dict[str, Any],
    slot: str | None = None,
    *,
    now: datetime | None = None,
) -> tuple[bool, str, str]:
    """Check whether the current IST publish slot is still free.

    Returns `(allowed, status, slot_key)`. One post per slot: `am` and `pm`
    both allow a daily post, while a second run in the same slot is blocked.
    """
    key = slot_id(slot, now)
    entry = _schedule_map(ledger).get(key)
    if not isinstance(entry, dict):
        return True, "pending", key
    status = str(entry.get("status") or "pending").lower()
    if status in BLOCKING_STATUSES:
        return False, status, key
    if status in {"pending", "failed"}:
        return True, status, key
    return False, status, key


def claim_slot(
    ledger: dict[str, Any],
    fingerprint: str,
    *,
    slot: str | None = None,
    run_url: str | None = None,
    now: datetime | None = None,
) -> str:
    """Reserve the current IST publish slot before calling Meta Graph API."""
    allowed, status, key = slot_publish_readiness(ledger, slot, now=now)
    if not allowed:
        raise RuntimeError(f"Cannot claim publish slot {key}: status is '{status}'.")

    prune_slots(ledger, now=now)
    timestamp = utc_now()
    entry = _schedule_map(ledger).setdefault(key, {})
    entry["status"] = "in_progress"
    entry["fingerprint"] = fingerprint
    entry["claimed_at"] = timestamp
    entry["updated_at"] = timestamp
    entry.pop("error", None)
    if run_url:
        entry["run_url"] = str(run_url)
    return key


def record_slot_outcome(
    ledger: dict[str, Any],
    key: str,
    *,
    status: str,
    external_id: str | None = None,
    permalink: str | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    """Update the slot claim with the final publishing outcome."""
    normalized = status.strip().lower()
    if normalized not in VALID_OUTCOME_STATUSES:
        raise ValueError(f"Unsupported slot outcome status: {status}")

    entry = _schedule_map(ledger).setdefault(key, {})
    entry["status"] = normalized
    entry["updated_at"] = utc_now()
    if external_id:
        entry["external_id"] = str(external_id)
    if permalink:
        entry["permalink"] = str(permalink)
    if error:
        entry["error"] = " ".join(str(error).split())[:500]
    elif normalized in {"submitted", "succeeded"}:
        entry.pop("error", None)
    return entry
