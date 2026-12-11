"""CLI helper to exchange a short-lived Meta User Token for a long-lived Page Token.

Run locally when setting up FB_PAGE_ID and FB_PAGE_ACCESS_TOKEN for GitHub Secrets.
"""
from __future__ import annotations

import argparse
import os
import sys

from facebook_graph import (
    DEFAULT_GRAPH_API_VERSION,
    FacebookGraphClient,
    FacebookGraphError,
    exchange_user_token,
    fetch_managed_pages,
    redact_secret,
)


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name, "").strip()
    return value if value else default


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Exchange or inspect Meta Graph API tokens without Zapier."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--exchange",
        action="store_true",
        help="Exchange FB_SHORT_LIVED_USER_TOKEN (or --user-token) into Page Access Tokens.",
    )
    mode.add_argument(
        "--debug",
        action="store_true",
        help="Inspect FB_PAGE_ACCESS_TOKEN validity, expiry, and granted permissions.",
    )
    parser.add_argument("--user-token", default="", help="Short-lived User Access Token.")
    parser.add_argument(
        "--show-token",
        action="store_true",
        help="Print the resulting Page Access Token in stdout (masked by default).",
    )
    args = parser.parse_args()

    api_version = _env("FB_GRAPH_API_VERSION", DEFAULT_GRAPH_API_VERSION)
    app_id = _env("FB_APP_ID")
    app_secret = _env("FB_APP_SECRET")

    if args.debug:
        page_id = _env("FB_PAGE_ID")
        page_token = _env("FB_PAGE_ACCESS_TOKEN")
        if not page_id or not page_token or not app_id or not app_secret:
            print("ERROR: --debug requires FB_PAGE_ID, FB_PAGE_ACCESS_TOKEN, FB_APP_ID, and FB_APP_SECRET.")
            return 1
        try:
            client = FacebookGraphClient(page_id, page_token, api_version=api_version)
            info = client.debug_token(app_id, app_secret)
        except FacebookGraphError as exc:
            print(f"ERROR: {redact_secret(str(exc), page_token, app_secret)}")
            return 1

        print(f"Valid:       {info['is_valid']}")
        print(f"Type:        {info['type']}")
        print(
            "Expiry:      never"
            if info["days_until_expiry"] is None
            else f"Expiry:      ~{info['days_until_expiry']} days"
        )
        print(f"Scopes:      {', '.join(info['scopes'])}")
        if info["missing_permissions"]:
            print("Missing:     " + ", ".join(info["missing_permissions"]))
            return 1
        return 0 if info["is_valid"] else 1

    user_token = (args.user_token or _env("FB_SHORT_LIVED_USER_TOKEN")).strip()
    if not user_token or not app_id or not app_secret:
        print(
            "ERROR: --exchange requires FB_APP_ID, FB_APP_SECRET, and "
            "FB_SHORT_LIVED_USER_TOKEN (or --user-token)."
        )
        return 1

    try:
        exchanged = exchange_user_token(user_token, app_id, app_secret, api_version=api_version)
        long_user_token = str(exchanged["access_token"])
        pages = fetch_managed_pages(long_user_token, api_version=api_version)
    except FacebookGraphError as exc:
        print(f"ERROR: {redact_secret(str(exc), user_token, app_secret)}")
        return 1

    if not pages:
        print("No Facebook Pages returned by /me/accounts for this user token.")
        return 1

    print(f"Found {len(pages)} managed Facebook Page(s):")
    for page in pages:
        token_val = page["access_token"]
        display_token = (
            token_val
            if args.show_token
            else (f"{token_val[:8]}...{token_val[-4:]}" if len(token_val) > 12 else "[MASKED]")
        )
        tasks = ", ".join(page["tasks"]) or "none"
        print(f"- {page['name']} | FB_PAGE_ID={page['id']} | tasks=[{tasks}]")
        print(f"  FB_PAGE_ACCESS_TOKEN={display_token}")

    if not args.show_token:
        print("\nRe-run with --show-token when ready to copy FB_PAGE_ACCESS_TOKEN into GitHub Secrets.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
