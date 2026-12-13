"""Publish the generated Facebook Page photo post directly via Meta Graph API.

Publishing is opt-in and requires --publish plus ALLOW_FACEBOOK_PUBLISHING=YES.
Every Graph API write is claimed and checkpointed in the repository ledger before
sending the request, so retries never double-post the same content.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from facebook_graph import (
    DEFAULT_GRAPH_API_VERSION,
    FacebookGraphClient,
    FacebookGraphError,
    _validate_photo_file,
    redact_secret,
    validate_graph_version,
    validate_page_id,
)
from publishing_ledger import (
    LEDGER_PATH,
    claim_facebook,
    claim_slot,
    load_ledger,
    normalize_slot,
    publish_readiness,
    record_outcome,
    record_slot_outcome,
    save_ledger,
    slot_publish_readiness,
)

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_FILE = ROOT / "data" / "publishing" / "latest_content.json"
CONTENT_HISTORY_PATH = ROOT / "data" / "publishing" / "content_history.json"
LAST_RESULT_FILE = ROOT / "data" / "publishing" / "last_publish_result.json"


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name, "").strip()
    return value if value else default


def load_package(package_file: Path = PACKAGE_FILE) -> dict[str, Any]:
    if not package_file.is_file():
        raise FileNotFoundError(f"Generated content package is missing: {package_file}")
    package = json.loads(package_file.read_text(encoding="utf-8"))
    if not isinstance(package, dict):
        raise ValueError("Generated content package must be a JSON object.")
    if package.get("status") != "generated_not_published":
        raise ValueError("Content package is not in the expected 'generated_not_published' state.")
    fb = package.get("facebook")
    if not isinstance(fb, dict):
        raise ValueError("Content package is missing the 'facebook' object.")
    return package


def resolve_image_paths(package: dict[str, Any]) -> list[Path]:
    fb = package["facebook"]
    raw_list = fb.get("image_paths")
    candidates_raw: list[str] = []
    if isinstance(raw_list, list) and raw_list:
        candidates_raw = [str(item).strip() for item in raw_list if str(item).strip()]
    elif fb.get("image_path"):
        candidates_raw = [str(fb["image_path"]).strip()]

    if not candidates_raw:
        raise ValueError("Content package is missing 'facebook.image_paths' or 'facebook.image_path'.")

    resolved: list[Path] = []
    for raw_path in candidates_raw:
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = (ROOT / candidate).resolve()
        else:
            candidate = candidate.resolve()
        resolved.append(candidate)
    return resolved


def resolve_image_path(package: dict[str, Any]) -> Path:
    return resolve_image_paths(package)[0]


def require_facebook_credentials() -> tuple[str, str, str]:
    page_id = _env("FB_PAGE_ID")
    token = _env("FB_PAGE_ACCESS_TOKEN")
    api_version = _env("FB_GRAPH_API_VERSION", DEFAULT_GRAPH_API_VERSION)

    missing = []
    if not page_id:
        missing.append("FB_PAGE_ID")
    if not token:
        missing.append("FB_PAGE_ACCESS_TOKEN")
    if missing:
        raise SystemExit("Missing required Facebook configuration: " + ", ".join(missing))

    try:
        validated_page_id = validate_page_id(page_id)
        validated_version = validate_graph_version(api_version)
    except ValueError as exc:
        raise SystemExit(f"Invalid Facebook configuration: {exc}") from exc

    return validated_page_id, token, validated_version


def _run_git(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(ROOT),
        text=True,
        capture_output=True,
        check=check,
    )


def _normalize_title(value: Any) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).split())


def mark_history_status(
    topic_title: str,
    status: str,
    *,
    path: Path = CONTENT_HISTORY_PATH,
    fingerprint: str | None = None,
) -> bool:
    """Update the content-history entry for a topic so dedup reflects the real outcome.

    Failed topics are released for regeneration; published topics stay blocked.
    """
    normalized = _normalize_title(topic_title)
    if not normalized or not path.is_file():
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False

    if isinstance(payload, dict) and isinstance(payload.get("topics"), list):
        entries = payload["topics"]
    elif isinstance(payload, list):
        entries = payload
    else:
        return False

    changed = False
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        title = entry.get("topic_title") or entry.get("title")
        if _normalize_title(title) != normalized:
            continue
        if entry.get("status") != status:
            entry["status"] = status
            changed = True
        if fingerprint and entry.get("content_fingerprint") != fingerprint:
            entry["content_fingerprint"] = fingerprint
            changed = True

    if changed:
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return changed


def checkpoint_git_state(commit_message: str) -> None:
    """Commit and push updated ledger and content history to origin/main."""
    if _env("SKIP_GIT_CHECKPOINT") == "1":
        return

    paths_to_stage: list[str] = []
    for path in (LEDGER_PATH, CONTENT_HISTORY_PATH):
        if path.exists():
            paths_to_stage.append(path.relative_to(ROOT).as_posix())
    if not paths_to_stage:
        return

    _run_git(["config", "user.name", "github-actions[bot]"])
    _run_git(["config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"])
    _run_git(["add", "--", *paths_to_stage])

    diff = _run_git(["diff", "--cached", "--quiet"], check=False)
    if diff.returncode == 0:
        return

    _run_git(["commit", "-m", f"{commit_message} [skip ci]"])

    last_err = ""
    for attempt in range(1, 4):
        pull = _run_git(["pull", "--rebase", "--autostash", "origin", "main"], check=False)
        if pull.returncode != 0:
            last_err = pull.stderr or pull.stdout
            time.sleep(attempt)
            continue
        push = _run_git(["push", "origin", "HEAD:main"], check=False)
        if push.returncode == 0:
            return
        last_err = push.stderr or push.stdout
        time.sleep(attempt)

    raise RuntimeError(f"Failed to push ledger checkpoint to origin/main: {last_err[:300]}")


def _checkpoint_or_log(message: str) -> bool:
    """Checkpoint the ledger; return False with a clean message instead of a traceback."""
    try:
        checkpoint_git_state(message)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return False
    return True


def run_dry_run(
    *,
    package_file: Path = PACKAGE_FILE,
    ledger_path: Path = LEDGER_PATH,
    slot: str | None = None,
) -> int:
    package = load_package(package_file)
    fb = package["facebook"]
    caption = str(fb.get("caption") or "").strip()
    if not caption:
        raise ValueError("Facebook caption is empty.")

    image_paths = resolve_image_paths(package)
    validated_slides = [_validate_photo_file(p) for p in image_paths]
    total_bytes = sum(size for _, size in validated_slides)

    page_id = _env("FB_PAGE_ID")
    if page_id:
        validate_page_id(page_id)

    ledger = load_ledger(ledger_path)
    allowed, status, fingerprint = publish_readiness(ledger, package)
    resolved_slot = normalize_slot(slot or _env("PUBLISH_SLOT"))
    slot_allowed, slot_status, slot_key = slot_publish_readiness(ledger, resolved_slot)

    print("Dry-run payload validation PASSED:")
    print(f"  Topic:       {package.get('source_topic', {}).get('title', 'Untitled')}")
    print(f"  Fingerprint: {fingerprint[:16]}...")
    print(f"  Ledger:      status={status}, allowed={allowed}")
    print(f"  Slot:        {slot_key} (status={slot_status}, allowed={slot_allowed})")
    print(f"  Slides:      {len(image_paths)} validated ({total_bytes} bytes total)")
    for idx, (path, (mime, size)) in enumerate(zip(image_paths, validated_slides), 1):
        print(f"    [{idx}] {path.name} ({mime}, {size} bytes)")
    print(f"  Caption len: {len(caption)} chars")
    return 0


def run_check_auth() -> int:
    page_id, token, api_version = require_facebook_credentials()
    client = FacebookGraphClient(page_id, token, api_version=api_version)

    try:
        page_info = client.verify_page_access()
    except FacebookGraphError as exc:
        print(f"ERROR: Facebook Page access check failed: {redact_secret(str(exc), token)}")
        return 1

    print(f"Connected Page: {page_info.get('name') or '(unnamed)'} (ID: {page_info['id']})")
    if page_info.get("link"):
        print(f"Page URL:       {page_info['link']}")

    app_id = _env("FB_APP_ID")
    app_secret = _env("FB_APP_SECRET")
    if app_id and app_secret:
        try:
            debug = client.debug_token(app_id, app_secret)
        except FacebookGraphError as exc:
            print(
                f"ERROR: /debug_token failed: {redact_secret(str(exc), token, app_secret)}"
            )
            return 1

        print(f"Token valid:    {debug['is_valid']} (type: {debug['type'] or 'unknown'})")
        if debug["days_until_expiry"] is None:
            print("Token expiry:   never expires (or permanent Page token)")
        else:
            print(f"Token expiry:   ~{debug['days_until_expiry']} days remaining")
        print(f"Granted scopes: {', '.join(debug['scopes']) or '(none reported)'}")
        if not debug["is_valid"]:
            print("ERROR: Token is not valid according to /debug_token.")
            return 1
        if debug["missing_permissions"]:
            print(
                "ERROR: Token is missing required permissions: "
                + ", ".join(debug["missing_permissions"])
            )
            return 1
    else:
        print("Note: FB_APP_ID / FB_APP_SECRET not set; skipped /debug_token expiry & scope inspection.")

    return 0


def run_publish(
    *,
    package_file: Path = PACKAGE_FILE,
    ledger_path: Path = LEDGER_PATH,
    result_file: Path = LAST_RESULT_FILE,
    client_factory: Any = None,
    slot: str | None = None,
) -> int:
    if _env("ALLOW_FACEBOOK_PUBLISHING") != "YES":
        print("Refusing to publish: ALLOW_FACEBOOK_PUBLISHING must equal 'YES'.")
        return 1

    package = load_package(package_file)
    if package.get("dry_run") is True:
        print("Refusing to publish: latest_content.json was generated with --dry-run.")
        return 1

    fb = package["facebook"]
    caption = str(fb.get("caption") or "").strip()
    if not caption:
        print("Refusing to publish: Facebook caption is empty.")
        return 1
    image_paths = resolve_image_paths(package)
    for image_path in image_paths:
        _validate_photo_file(image_path)

    try:
        resolved_slot = normalize_slot(slot or _env("PUBLISH_SLOT"))
    except ValueError as exc:
        print(f"Refusing to publish: {exc}")
        return 1

    page_id, token, api_version = require_facebook_credentials()
    client = (
        client_factory(page_id, token, api_version)
        if client_factory is not None
        else FacebookGraphClient(page_id, token, api_version=api_version)
    )

    # Pre-flight verification BEFORE claiming the ledger prevents invalid
    # credentials from leaving a stuck `in_progress` claim behind.
    try:
        page_info = client.verify_page_access()
        print(f"Verified Facebook Page: {page_info.get('name') or page_info['id']}")
    except FacebookGraphError as exc:
        print(f"ERROR: Pre-flight Page verification failed: {redact_secret(str(exc), token)}")
        return 1

    ledger = load_ledger(ledger_path)
    topic_title = str((package.get("source_topic") or {}).get("title") or "")

    slot_allowed, slot_status, slot_key = slot_publish_readiness(ledger, resolved_slot)
    if not slot_allowed:
        if slot_status in {"submitted", "succeeded"}:
            print(f"Duplicate protection: publish slot {slot_key} already posted (status '{slot_status}'). Skipping.")
            return 0
        print(
            f"Refusing to auto-retry publish slot {slot_key} because status is '{slot_status}'. "
            "Check your Facebook Page, then update the 'schedule' entry in "
            "data/publishing/publishing_ledger.json to 'succeeded' or 'failed'."
        )
        return 1

    allowed, status, fingerprint = publish_readiness(ledger, package)
    if not allowed:
        if status in {"submitted", "succeeded"}:
            print(
                f"Duplicate protection: content {fingerprint[:12]} already has status '{status}'. Skipping."
            )
            return 0
        print(
            f"Refusing to auto-retry content {fingerprint[:12]} because ledger status is '{status}'. "
            "Check your Facebook Page, then update data/publishing/publishing_ledger.json manually "
            "to 'succeeded' or 'failed'."
        )
        return 1

    run_url = _env("GITHUB_RUN_URL") or None
    fingerprint, _ = claim_facebook(ledger, package, run_url=run_url)
    claim_slot(ledger, fingerprint, slot=resolved_slot, run_url=run_url)
    save_ledger(ledger, ledger_path)
    if not _checkpoint_or_log(f"Claim Facebook post {fingerprint[:12]} ({slot_key})"):
        record_outcome(
            ledger,
            fingerprint,
            status="failed",
            error="Ledger checkpoint failed before publishing; no Graph API call was made.",
        )
        record_slot_outcome(
            ledger,
            slot_key,
            status="failed",
            error="Ledger checkpoint failed before publishing; no Graph API call was made.",
        )
        save_ledger(ledger, ledger_path)
        return 1

    try:
        result = client.publish_multi_photo(image_paths, caption)
    except FacebookGraphError as exc:
        safe_err = redact_secret(str(exc), token)
        outcome_status = "failed" if exc.is_definite_non_publish else "unknown"
        record_outcome(ledger, fingerprint, status=outcome_status, error=safe_err)
        record_slot_outcome(ledger, slot_key, status=outcome_status, error=safe_err)
        if outcome_status == "failed":
            mark_history_status(topic_title, "failed", fingerprint=fingerprint)
        save_ledger(ledger, ledger_path)
        _checkpoint_or_log(f"Record Facebook {outcome_status} for {fingerprint[:12]}")
        print(f"ERROR: Facebook publish failed ({outcome_status}): {safe_err}")
        return 1
    except Exception as exc:
        safe_err = redact_secret(f"{type(exc).__name__}: {exc}", token)
        record_outcome(ledger, fingerprint, status="unknown", error=safe_err)
        record_slot_outcome(ledger, slot_key, status="unknown", error=safe_err)
        save_ledger(ledger, ledger_path)
        _checkpoint_or_log(f"Record Facebook unknown outcome for {fingerprint[:12]}")
        print(f"ERROR: Unexpected failure during Facebook publish: {safe_err}")
        return 1

    record_outcome(
        ledger,
        fingerprint,
        status="submitted",
        external_id=result.get("external_id"),
        photo_id=result.get("photo_id"),
        permalink=result.get("permalink"),
    )
    record_slot_outcome(
        ledger,
        slot_key,
        status="submitted",
        external_id=result.get("external_id"),
        permalink=result.get("permalink"),
    )
    mark_history_status(topic_title, "submitted", fingerprint=fingerprint)
    save_ledger(ledger, ledger_path)
    _checkpoint_or_log(f"Record Facebook publish {fingerprint[:12]}")

    result_file.parent.mkdir(parents=True, exist_ok=True)
    result_file.write_text(
        json.dumps({"fingerprint": fingerprint, "slot": slot_key, **result}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Published Facebook Page photo post for slot {slot_key}! ID={result.get('external_id')}")
    if result.get("permalink"):
        print(f"Permalink: {result['permalink']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Direct Facebook Page publisher via Meta Graph API.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true", help="Validate generated package without Graph API calls.")
    group.add_argument("--check-auth", action="store_true", help="Verify Facebook Page token and permissions.")
    group.add_argument("--publish", action="store_true", help="Publish generated photo post to Facebook Page.")
    parser.add_argument(
        "--slot",
        choices=("am", "pm", "auto"),
        default="auto",
        help="Publish slot for idempotency (09:00 vs 17:00 IST). Defaults to PUBLISH_SLOT or IST clock.",
    )
    args = parser.parse_args()

    if args.dry_run:
        return run_dry_run(slot=args.slot)
    if args.check_auth:
        return run_check_auth()
    return run_publish(slot=args.slot)


if __name__ == "__main__":
    sys.exit(main())
