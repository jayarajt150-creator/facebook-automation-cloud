"""Direct Meta Graph API client for Facebook Page publishing (no Zapier)."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import json
import requests
from PIL import Image, UnidentifiedImageError

DEFAULT_GRAPH_API_VERSION = "v22.0"
GRAPH_API_BASE = "https://graph.facebook.com"
FB_PAGE_ID_RE = re.compile(r"^\d{5,30}$")
GRAPH_VERSION_RE = re.compile(r"^v\d+\.\d+$")
MAX_FB_PHOTO_BYTES = 10 * 1024 * 1024
MAX_CAPTION_LENGTH = 60_000
REQUIRED_PERMISSIONS = ("pages_manage_posts", "pages_read_engagement")


def redact_secret(text: str, *secrets: str) -> str:
    """Strip any secret values from error text or log output."""
    result = str(text or "")
    for secret in secrets:
        cleaned = (secret or "").strip()
        if cleaned and len(cleaned) >= 4:
            result = result.replace(cleaned, "[REDACTED]")
    return result


def validate_page_id(page_id: str) -> str:
    """Validate that FB_PAGE_ID is a numeric Facebook Page ID."""
    cleaned = (page_id or "").strip()
    if not cleaned:
        raise ValueError("FB_PAGE_ID is empty.")
    if not FB_PAGE_ID_RE.fullmatch(cleaned):
        raise ValueError(
            "FB_PAGE_ID must be a numeric Facebook Page ID (5-30 digits, e.g. 102345678901234)."
        )
    return cleaned


def validate_graph_version(version: str | None) -> str:
    """Validate Graph API version strings such as 'v22.0'."""
    cleaned = (version or DEFAULT_GRAPH_API_VERSION).strip()
    if not GRAPH_VERSION_RE.fullmatch(cleaned):
        raise ValueError(
            f"FB_GRAPH_API_VERSION must look like 'v22.0', got {cleaned!r}."
        )
    return cleaned


def build_post_permalink(
    page_id: str,
    post_id: str | None,
    photo_id: str | None,
) -> str | None:
    """Construct a Facebook permalink from Graph API photo/post identifiers."""
    if post_id:
        pid = str(post_id).strip()
        if "_" in pid:
            owner_id, story_id = pid.split("_", 1)
            if owner_id and story_id:
                return f"https://www.facebook.com/{owner_id}/posts/{story_id}"
        if page_id and pid:
            return f"https://www.facebook.com/{page_id}/posts/{pid}"
    if photo_id:
        return f"https://www.facebook.com/photo/?fbid={str(photo_id).strip()}"
    return None


class FacebookGraphError(RuntimeError):
    """Structured error raised for Meta Graph API failures."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: int | None = None,
        error_subcode: int | None = None,
        error_type: str | None = None,
        fbtrace_id: str | None = None,
        is_transient: bool = False,
        is_auth_error: bool = False,
        is_definite_non_publish: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.error_subcode = error_subcode
        self.error_type = error_type
        self.fbtrace_id = fbtrace_id
        self.is_transient = is_transient
        self.is_auth_error = is_auth_error
        self.is_definite_non_publish = is_definite_non_publish


def _parse_graph_error(
    response: requests.Response,
    *secrets: str,
    default_message: str = "Meta Graph API request failed",
) -> FacebookGraphError:
    status_code = response.status_code
    error_code: int | None = None
    error_subcode: int | None = None
    error_type: str | None = None
    fbtrace_id: str | None = None
    is_transient = status_code >= 500 or status_code == 429
    detail = default_message

    try:
        payload = response.json()
    except ValueError:
        payload = None

    if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
        err = payload["error"]
        detail = str(err.get("message") or detail)
        if err.get("code") is not None:
            try:
                error_code = int(err["code"])
            except (TypeError, ValueError):
                error_code = None
        if err.get("error_subcode") is not None:
            try:
                error_subcode = int(err["error_subcode"])
            except (TypeError, ValueError):
                error_subcode = None
        if err.get("type"):
            error_type = str(err["type"])
        if err.get("fbtrace_id"):
            fbtrace_id = str(err["fbtrace_id"])
        if err.get("is_transient") is True:
            is_transient = True
    elif response.text:
        detail = response.text.strip()[:300]

    detail = redact_secret(detail, *secrets)
    is_auth_error = status_code in (401, 403) or error_code in {10, 102, 190, 200}
    # 4xx client/auth/permission/validation errors (except 408/429 or transient flags)
    # indicate Meta rejected the call before creating a post.
    is_definite_non_publish = (
        400 <= status_code < 500 and status_code not in (408, 429) and not is_transient
    )

    parts = [f"HTTP {status_code}: {detail}"]
    if error_code is not None:
        parts.append(f"code={error_code}")
    if error_subcode is not None:
        parts.append(f"subcode={error_subcode}")
    if fbtrace_id:
        parts.append(f"fbtrace_id={fbtrace_id}")
    if error_subcode == 5258005:
        parts.append(
            "Hint: Meta restricted API access for this App or Developer account (subcode 5258005) "
            "- check Meta for Developers -> Alerts/Required Actions and Meta Business Support Home "
            "(Account Quality) to complete account/app verification."
        )

    return FacebookGraphError(
        " | ".join(parts),
        status_code=status_code,
        error_code=error_code,
        error_subcode=error_subcode,
        error_type=error_type,
        fbtrace_id=fbtrace_id,
        is_transient=is_transient,
        is_auth_error=is_auth_error,
        is_definite_non_publish=is_definite_non_publish,
    )


def _validate_photo_file(image_path: Path) -> tuple[str, int]:
    """Verify image exists, is within Meta's byte limit, and is a valid PNG/JPEG."""
    if not image_path.is_file():
        raise FacebookGraphError(
            f"Image file does not exist: {image_path}",
            is_definite_non_publish=True,
        )
    size = image_path.stat().st_size
    if size <= 0:
        raise FacebookGraphError(
            f"Image file is empty: {image_path}",
            is_definite_non_publish=True,
        )
    if size > MAX_FB_PHOTO_BYTES:
        raise FacebookGraphError(
            f"Image file exceeds {MAX_FB_PHOTO_BYTES} bytes ({size} bytes).",
            is_definite_non_publish=True,
        )
    try:
        with Image.open(image_path) as img:
            fmt = (img.format or "").upper()
            img.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise FacebookGraphError(
            f"Invalid or corrupted image file: {image_path}",
            is_definite_non_publish=True,
        ) from exc

    if fmt == "PNG":
        mime = "image/png"
    elif fmt in {"JPEG", "JPG"}:
        mime = "image/jpeg"
    else:
        raise FacebookGraphError(
            f"Unsupported image format {fmt!r}; expected PNG or JPEG.",
            is_definite_non_publish=True,
        )
    return mime, size


class FacebookGraphClient:
    """Direct Meta Graph API client for a single Facebook Page."""

    def __init__(
        self,
        page_id: str,
        page_access_token: str,
        *,
        api_version: str = DEFAULT_GRAPH_API_VERSION,
        timeout: int = 60,
        session: requests.Session | None = None,
    ) -> None:
        self.page_id = validate_page_id(page_id)
        token = (page_access_token or "").strip()
        if not token:
            raise ValueError("FB_PAGE_ACCESS_TOKEN is empty.")
        self.page_access_token = token
        self.api_version = validate_graph_version(api_version)
        self.timeout = timeout
        self.session = session or requests.Session()

    def _url(self, path: str) -> str:
        clean_path = path.lstrip("/")
        return f"{GRAPH_API_BASE}/{self.api_version}/{clean_path}"

    def _headers(self, bearer_token: str | None = None) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {bearer_token or self.page_access_token}",
            "User-Agent": "facebook-automation-cloud/1.0",
        }

    def verify_page_access(self) -> dict[str, Any]:
        """Verify that the Page Access Token can read the target Facebook Page."""
        url = self._url(self.page_id)
        try:
            response = self.session.get(
                url,
                headers=self._headers(),
                params={"fields": "id,name,link"},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise FacebookGraphError(
                redact_secret(
                    f"Network error verifying Facebook Page access ({type(exc).__name__}): {exc}",
                    self.page_access_token,
                ),
                is_transient=True,
                is_definite_non_publish=False,
            ) from exc

        if not response.ok:
            raise _parse_graph_error(
                response,
                self.page_access_token,
                default_message="Failed to verify Facebook Page access",
            )

        data = response.json()
        if not isinstance(data, dict) or str(data.get("id") or "") != self.page_id:
            raise FacebookGraphError(
                "Meta Graph API returned an unexpected Page object during verification.",
                status_code=response.status_code,
                is_definite_non_publish=True,
            )
        return {
            "id": str(data.get("id")),
            "name": str(data.get("name") or ""),
            "link": str(data.get("link") or ""),
        }

    def debug_token(self, app_id: str, app_secret: str) -> dict[str, Any]:
        """Inspect token validity, expiration, and granted scopes via /debug_token."""
        clean_app_id = (app_id or "").strip()
        clean_app_secret = (app_secret or "").strip()
        if not clean_app_id or not clean_app_secret:
            raise ValueError("FB_APP_ID and FB_APP_SECRET are required for debug_token.")

        app_token = f"{clean_app_id}|{clean_app_secret}"
        url = self._url("debug_token")
        try:
            response = self.session.get(
                url,
                headers=self._headers(app_token),
                params={"input_token": self.page_access_token},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise FacebookGraphError(
                redact_secret(
                    f"Network error calling /debug_token ({type(exc).__name__}): {exc}",
                    self.page_access_token,
                    clean_app_secret,
                ),
                is_transient=True,
            ) from exc

        if not response.ok:
            raise _parse_graph_error(
                response,
                self.page_access_token,
                clean_app_secret,
                default_message="Failed to debug Facebook token",
            )

        payload = response.json()
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            raise FacebookGraphError(
                "Unexpected /debug_token response structure.",
                status_code=response.status_code,
            )

        expires_at = data.get("expires_at")
        days_until_expiry: float | None = None
        if isinstance(expires_at, (int, float)) and expires_at > 0:
            now_ts = datetime.now(timezone.utc).timestamp()
            days_until_expiry = round((float(expires_at) - now_ts) / 86400.0, 2)

        scopes = [str(s) for s in (data.get("scopes") or []) if isinstance(s, str)]
        missing = [perm for perm in REQUIRED_PERMISSIONS if perm not in scopes]

        return {
            "is_valid": bool(data.get("is_valid")),
            "type": str(data.get("type") or ""),
            "app_id": str(data.get("app_id") or ""),
            "expires_at": int(expires_at) if isinstance(expires_at, (int, float)) else None,
            "days_until_expiry": days_until_expiry,
            "scopes": scopes,
            "missing_permissions": missing,
        }

    def publish_photo(
        self,
        image_path: Path,
        caption: str,
        *,
        published: bool = True,
    ) -> dict[str, Any]:
        """Upload a photo directly to /{page_id}/photos as a Page post."""
        clean_caption = (caption or "").strip()
        if not clean_caption:
            raise FacebookGraphError(
                "Caption cannot be empty.",
                is_definite_non_publish=True,
            )
        if len(clean_caption) > MAX_CAPTION_LENGTH:
            raise FacebookGraphError(
                f"Caption exceeds {MAX_CAPTION_LENGTH} characters ({len(clean_caption)}).",
                is_definite_non_publish=True,
            )

        mime, _ = _validate_photo_file(image_path)
        url = self._url(f"{self.page_id}/photos")

        try:
            with image_path.open("rb") as fh:
                response = self.session.post(
                    url,
                    headers=self._headers(),
                    data={
                        "caption": clean_caption,
                        "published": "true" if published else "false",
                    },
                    files={"source": (image_path.name, fh, mime)},
                    timeout=self.timeout,
                )
        except requests.RequestException as exc:
            raise FacebookGraphError(
                redact_secret(
                    f"Network error publishing photo ({type(exc).__name__}): {exc}",
                    self.page_access_token,
                ),
                is_transient=True,
                is_definite_non_publish=False,
            ) from exc

        if not response.ok:
            raise _parse_graph_error(
                response,
                self.page_access_token,
                default_message="Failed to publish photo to Facebook Page",
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise FacebookGraphError(
                "Meta Graph API returned non-JSON response after photo upload.",
                status_code=response.status_code,
                is_definite_non_publish=False,
            ) from exc

        if not isinstance(payload, dict):
            raise FacebookGraphError(
                "Meta Graph API returned an invalid response object after photo upload.",
                status_code=response.status_code,
                is_definite_non_publish=False,
            )

        photo_id = str(payload.get("id") or "").strip() or None
        post_id = str(payload.get("post_id") or "").strip() or None
        external_id = post_id or photo_id
        if not external_id:
            raise FacebookGraphError(
                "Meta Graph API response did not include 'post_id' or 'id'.",
                status_code=response.status_code,
                is_definite_non_publish=False,
            )

        permalink = build_post_permalink(self.page_id, post_id, photo_id)
        return {
            "photo_id": photo_id,
            "post_id": post_id,
            "external_id": external_id,
            "permalink": permalink,
            "raw_keys": sorted(payload.keys()),
        }

    def publish_multi_photo(
        self,
        image_paths: list[Path],
        caption: str,
    ) -> dict[str, Any]:
        """Publish 1 or more photos as a single Facebook Page post (carousel-style)."""
        if not image_paths:
            raise FacebookGraphError(
                "At least one image path is required to publish.",
                is_definite_non_publish=True,
            )
        clean_caption = (caption or "").strip()
        if not clean_caption:
            raise FacebookGraphError(
                "Caption cannot be empty.",
                is_definite_non_publish=True,
            )
        if len(clean_caption) > MAX_CAPTION_LENGTH:
            raise FacebookGraphError(
                f"Caption exceeds {MAX_CAPTION_LENGTH} characters ({len(clean_caption)}).",
                is_definite_non_publish=True,
            )

        validated = [(p, *_validate_photo_file(p)) for p in image_paths]
        if len(validated) == 1:
            return self.publish_photo(validated[0][0], clean_caption, published=True)

        photo_ids: list[str] = []
        photos_url = self._url(f"{self.page_id}/photos")
        for path, mime, _ in validated:
            try:
                with path.open("rb") as fh:
                    resp = self.session.post(
                        photos_url,
                        headers=self._headers(),
                        data={"published": "false"},
                        files={"source": (path.name, fh, mime)},
                        timeout=self.timeout,
                    )
            except requests.RequestException as exc:
                raise FacebookGraphError(
                    redact_secret(
                        f"Network error uploading slide {path.name} ({type(exc).__name__}): {exc}",
                        self.page_access_token,
                    ),
                    is_transient=True,
                    is_definite_non_publish=False,
                ) from exc

            if not resp.ok:
                raise _parse_graph_error(
                    resp,
                    self.page_access_token,
                    default_message=f"Failed to upload slide {path.name}",
                )
            try:
                upload_payload = resp.json()
            except ValueError as exc:
                raise FacebookGraphError(
                    f"Meta Graph API returned non-JSON response for slide {path.name}.",
                    status_code=resp.status_code,
                    is_definite_non_publish=True,
                ) from exc

            pid = str((upload_payload or {}).get("id") or "").strip() if isinstance(upload_payload, dict) else ""
            if not pid:
                raise FacebookGraphError(
                    f"Meta Graph API did not return a photo 'id' for slide {path.name}.",
                    status_code=resp.status_code,
                    is_definite_non_publish=True,
                )
            photo_ids.append(pid)

        feed_data: dict[str, str] = {"message": clean_caption}
        for idx, pid in enumerate(photo_ids):
            feed_data[f"attached_media[{idx}]"] = json.dumps({"media_fbid": pid})

        feed_url = self._url(f"{self.page_id}/feed")
        try:
            feed_resp = self.session.post(
                feed_url,
                headers=self._headers(),
                data=feed_data,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise FacebookGraphError(
                redact_secret(
                    f"Network error publishing multi-photo feed post ({type(exc).__name__}): {exc}",
                    self.page_access_token,
                ),
                is_transient=True,
                is_definite_non_publish=False,
            ) from exc

        if not feed_resp.ok:
            raise _parse_graph_error(
                feed_resp,
                self.page_access_token,
                default_message="Failed to publish multi-photo Facebook Page post",
            )

        try:
            feed_payload = feed_resp.json()
        except ValueError as exc:
            raise FacebookGraphError(
                "Meta Graph API returned non-JSON response after /feed publish.",
                status_code=feed_resp.status_code,
                is_definite_non_publish=False,
            ) from exc

        if not isinstance(feed_payload, dict):
            raise FacebookGraphError(
                "Meta Graph API returned an invalid response object after /feed publish.",
                status_code=feed_resp.status_code,
                is_definite_non_publish=False,
            )

        post_id = str(feed_payload.get("id") or "").strip()
        if not post_id:
            raise FacebookGraphError(
                "Meta Graph API /feed response did not include post 'id'.",
                status_code=feed_resp.status_code,
                is_definite_non_publish=False,
            )

        permalink = build_post_permalink(self.page_id, post_id, photo_ids[0])
        return {
            "photo_ids": photo_ids,
            "photo_id": photo_ids[0],
            "post_id": post_id,
            "external_id": post_id,
            "permalink": permalink,
            "raw_keys": sorted(feed_payload.keys()),
        }


def exchange_user_token(
    short_lived_user_token: str,
    app_id: str,
    app_secret: str,
    *,
    api_version: str = DEFAULT_GRAPH_API_VERSION,
    timeout: int = 30,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    """Exchange a short-lived User Access Token for a long-lived (~60-day) User Token."""
    clean_token = (short_lived_user_token or "").strip()
    clean_app_id = (app_id or "").strip()
    clean_app_secret = (app_secret or "").strip()
    version = validate_graph_version(api_version)
    if not clean_token or not clean_app_id or not clean_app_secret:
        raise ValueError("short_lived_user_token, app_id, and app_secret are required.")

    sess = session or requests.Session()
    url = f"{GRAPH_API_BASE}/{version}/oauth/access_token"
    try:
        response = sess.get(
            url,
            params={
                "grant_type": "fb_exchange_token",
                "client_id": clean_app_id,
                "client_secret": clean_app_secret,
                "fb_exchange_token": clean_token,
            },
            headers={"User-Agent": "facebook-automation-cloud/1.0"},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise FacebookGraphError(
            redact_secret(
                f"Network error exchanging user token ({type(exc).__name__}): {exc}",
                clean_token,
                clean_app_secret,
            ),
            is_transient=True,
        ) from exc

    if not response.ok:
        raise _parse_graph_error(
            response,
            clean_token,
            clean_app_secret,
            default_message="Failed to exchange short-lived user token",
        )

    data = response.json()
    if not isinstance(data, dict) or not data.get("access_token"):
        raise FacebookGraphError("Token exchange response did not contain 'access_token'.")
    return data


def fetch_managed_pages(
    long_lived_user_token: str,
    *,
    api_version: str = DEFAULT_GRAPH_API_VERSION,
    timeout: int = 30,
    session: requests.Session | None = None,
) -> list[dict[str, Any]]:
    """Fetch Pages managed by a User Token; Page Tokens from a long-lived User Token do not expire."""
    clean_token = (long_lived_user_token or "").strip()
    version = validate_graph_version(api_version)
    if not clean_token:
        raise ValueError("long_lived_user_token is required.")

    sess = session or requests.Session()
    url = f"{GRAPH_API_BASE}/{version}/me/accounts"
    try:
        response = sess.get(
            url,
            headers={
                "Authorization": f"Bearer {clean_token}",
                "User-Agent": "facebook-automation-cloud/1.0",
            },
            params={"fields": "id,name,access_token,tasks"},
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise FacebookGraphError(
            redact_secret(
                f"Network error fetching /me/accounts ({type(exc).__name__}): {exc}",
                clean_token,
            ),
            is_transient=True,
        ) from exc

    if not response.ok:
        raise _parse_graph_error(
            response,
            clean_token,
            default_message="Failed to fetch managed Facebook Pages",
        )

    payload = response.json()
    pages = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(pages, list):
        raise FacebookGraphError("Unexpected /me/accounts response structure.")

    results: list[dict[str, Any]] = []
    for page in pages:
        if not isinstance(page, dict):
            continue
        results.append(
            {
                "id": str(page.get("id") or ""),
                "name": str(page.get("name") or ""),
                "access_token": str(page.get("access_token") or ""),
                "tasks": [str(t) for t in (page.get("tasks") or []) if isinstance(t, str)],
            }
        )
    return results
