"""Generate Facebook-native post copy and a 1080x1350 PNG visual card.

Uses Gemini (with optional Google Search grounding and model fallbacks) to select
a fresh, non-duplicate topic, write engaging Facebook Page copy, optionally fetch
or generate background photography, and render a crisp editorial card with Pillow.
Use --dry-run for 100% offline deterministic generation without API calls.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import random
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, UnidentifiedImageError

from facebook_graph import MAX_FB_PHOTO_BYTES, redact_secret
from publishing_ledger import LEDGER_PATH, load_ledger, recent_topic_titles

ROOT = Path(__file__).resolve().parents[1]
PUBLISHING_DIR = ROOT / "data" / "publishing"
CONTENT_FILE = PUBLISHING_DIR / "latest_content.json"
CONTENT_HISTORY_FILE = PUBLISHING_DIR / "content_history.json"
MEDIA_DIR = PUBLISHING_DIR / "media"
CARD_PATH = MEDIA_DIR / "facebook_card.png"

WIDTH, HEIGHT = 1080, 1350
MAX_HISTORY_TOPICS = 200
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
DEFAULT_GEMINI_FALLBACK_MODELS = "gemini-3.5-flash-lite,gemini-2.5-flash"
USER_AGENT = "facebook-automation-cloud/1.0"

DEFAULT_CONTENT_PILLARS = [
    "AI FRONTIER: Practical Claude, ChatGPT, and Gemini workflows, hidden features, prompt tricks, and real power-user setups",
    "TECH TIPS & TRICKS: Useful Android, iPhone, Windows, Mac, Chrome, and WhatsApp shortcuts most people miss",
    "AI TOOLBOX: Time-saving AI tools, free web utilities, automation tricks, and surprising everyday capabilities",
    "TREND RADAR: Viral internet stories, emerging social trends, and breaking creator-economy shifts",
    "BRAIN GLITCHES: Psychological quirks, cognitive biases, human behaviour facts, and memory illusions",
    "BRAND CHAOS: Clever marketing campaigns, iconic brand rivalries, ad stunts, and comeback stories",
    "WEIRD FACTS: Surprising real-world inventions, odd history, and counterintuitive science facts",
    "DIGITAL HACKS: Privacy tricks, productivity shortcuts, and underrated free websites",
    "MARKETING PSYCHOLOGY: Pricing psychology, persuasion techniques, and why people click or buy",
]

PALETTES = [
    ((11, 25, 22), (24, 72, 58), (110, 231, 183)),    # Emerald editorial
    ((14, 21, 38), (34, 58, 108), (125, 211, 252)),   # Midnight cobalt
    ((26, 17, 36), (76, 40, 104), (216, 180, 254)),   # Plum slate
    ((28, 20, 14), (92, 52, 24), (253, 186, 116)),    # Warm espresso
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name, "").strip()
    return value if value else default


def load_content_pillars() -> list[str]:
    """Load custom content pillars from CONTENT_PILLARS_JSON or use defaults."""
    raw = _env("CONTENT_PILLARS_JSON")
    if not raw:
        return list(DEFAULT_CONTENT_PILLARS)
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("CONTENT_PILLARS_JSON must be valid JSON.") from exc
    if not isinstance(parsed, list) or not all(isinstance(p, str) and p.strip() for p in parsed):
        raise ValueError("CONTENT_PILLARS_JSON must be a JSON array of non-empty strings.")
    return [p.strip() for p in parsed]


def load_content_history(path: Path = CONTENT_HISTORY_FILE) -> dict[str, Any]:
    if not path.exists():
        return {"version": 1, "topics": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "topics": []}
    if not isinstance(data, dict) or not isinstance(data.get("topics"), list):
        return {"version": 1, "topics": []}
    return data


def save_content_history(history: dict[str, Any], path: Path = CONTENT_HISTORY_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    topics = history.get("topics")
    if isinstance(topics, list) and len(topics) > MAX_HISTORY_TOPICS:
        history["topics"] = topics[-MAX_HISTORY_TOPICS:]
    path.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def known_topic_titles(
    history_path: Path = CONTENT_HISTORY_FILE,
    ledger_path: Path = LEDGER_PATH,
) -> set[str]:
    """Collect previously covered topic titles from both history and ledger."""
    titles: set[str] = set()
    history = load_content_history(history_path)
    for entry in history.get("topics", []):
        if isinstance(entry, dict):
            raw = entry.get("title")
        elif isinstance(entry, str):
            raw = entry
        else:
            raw = None
        if isinstance(raw, str) and raw.strip():
            titles.add(" ".join(raw.strip().lower().split()))
    try:
        ledger = load_ledger(ledger_path)
        titles |= recent_topic_titles(ledger)
    except ValueError:
        pass
    return titles


def normalize_hashtags(raw: Any) -> list[str]:
    """Normalize hashtags into clean unique #Tag strings (max 6)."""
    if isinstance(raw, str):
        tokens = re.split(r"[\s,]+", raw.strip())
    elif isinstance(raw, list):
        tokens = [str(item).strip() for item in raw]
    else:
        tokens = []

    cleaned: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        tag = re.sub(r"[^A-Za-z0-9_]", "", token.lstrip("#"))
        if not tag:
            continue
        formatted = f"#{tag}"
        key = formatted.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(formatted)
        if len(cleaned) >= 6:
            break
    return cleaned or ["#TechTips", "#AIWorkflow", "#DailyInsights"]


def assemble_facebook_caption(
    hook: str,
    body: str,
    cta: str,
    hashtags: list[str],
) -> str:
    """Build a clean, readable Facebook Page caption from structured parts."""
    sections = [
        hook.strip(),
        body.strip(),
        cta.strip(),
        " ".join(normalize_hashtags(hashtags)),
    ]
    return "\n\n".join(part for part in sections if part)


def _extract_json_object(text: str) -> dict[str, Any]:
    """Extract a JSON object from raw Gemini text (handling fenced code blocks)."""
    stripped = (text or "").strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*", "", stripped, flags=re.IGNORECASE)
        stripped = re.sub(r"\s*```$", "", stripped)
    try:
        obj = json.loads(stripped)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass

    start = stripped.find("{")
    end = stripped.rfind("}")
    if start != -1 and end > start:
        obj = json.loads(stripped[start : end + 1])
        if isinstance(obj, dict):
            return obj
    raise ValueError("Gemini response did not contain a valid JSON object.")


def _extract_gemini_text_and_sources(payload: dict[str, Any]) -> tuple[str, list[str]]:
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("Gemini response contained no candidates.")
    first = candidates[0] if isinstance(candidates[0], dict) else {}
    content = first.get("content") if isinstance(first.get("content"), dict) else {}
    parts = content.get("parts") if isinstance(content.get("parts"), list) else []
    text_chunks = [
        str(part.get("text"))
        for part in parts
        if isinstance(part, dict) and isinstance(part.get("text"), str)
    ]
    text = "\n".join(text_chunks).strip()
    if not text:
        raise ValueError("Gemini candidate returned empty text.")

    urls: list[str] = []
    grounding = first.get("groundingMetadata")
    if isinstance(grounding, dict):
        chunks = grounding.get("groundingChunks") or []
        for chunk in chunks:
            if isinstance(chunk, dict):
                web = chunk.get("web")
                if isinstance(web, dict) and isinstance(web.get("uri"), str):
                    uri = web["uri"].strip()
                    if uri.startswith("https://") and uri not in urls:
                        urls.append(uri)
    return text, urls[:5]


def _call_gemini_generate(
    api_key: str,
    model: str,
    prompt: str,
    *,
    use_search_grounding: bool,
    timeout: int = 60,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    url = f"{GEMINI_API_BASE}/{model}:generateContent"
    body: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.85,
            "maxOutputTokens": 4096,
        },
    }
    if use_search_grounding:
        body["tools"] = [{"google_search": {}}]
    else:
        body["generationConfig"]["responseMimeType"] = "application/json"

    sess = session or requests.Session()
    response = sess.post(
        url,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
            "User-Agent": USER_AGENT,
        },
        json=body,
        timeout=timeout,
    )
    if not response.ok:
        detail = redact_secret(response.text[:300], api_key)
        raise RuntimeError(f"Gemini {model} failed (HTTP {response.status_code}): {detail}")
    return response.json()


def discover_gemini_flash_models(
    api_key: str,
    *,
    timeout: int = 20,
    session: requests.Session | None = None,
) -> list[str]:
    """Query Gemini /v1beta/models to discover currently available Flash models."""
    excluded_tokens = ("embedding", "tts", "image", "audio", "live")
    sess = session or requests.Session()
    try:
        response = sess.get(
            GEMINI_API_BASE,
            headers={
                "x-goog-api-key": api_key,
                "User-Agent": USER_AGENT,
            },
            timeout=timeout,
        )
        if not response.ok:
            return []
        payload = response.json()
    except Exception:
        return []

    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        return []

    candidates: list[tuple[tuple[int, ...], int, str]] = []
    for entry in models:
        if not isinstance(entry, dict):
            continue
        methods = entry.get("supportedGenerationMethods") or []
        if "generateContent" not in methods:
            continue
        raw_name = str(entry.get("name") or "").strip()
        short_name = raw_name[7:] if raw_name.startswith("models/") else raw_name
        lower = short_name.lower()
        if not lower.startswith("gemini-") or "flash" not in lower:
            continue
        if any(tok in lower for tok in excluded_tokens):
            continue

        version_match = re.match(r"^gemini-(\d+)(?:\.(\d+))?", lower)
        ver_tuple = (
            (int(version_match.group(1)), int(version_match.group(2) or 0))
            if version_match
            else (0, 0)
        )
        # Prefer standard flash before lite/exp variants at the same version
        is_non_lite = 1 if ("lite" not in lower and "exp" not in lower) else 0
        candidates.append((ver_tuple, is_non_lite, short_name))

    candidates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return [item[2] for item in candidates[:4]]


def generate_post_with_gemini(
    api_key: str,
    pillar: str,
    excluded_titles: set[str],
    *,
    primary_model: str = DEFAULT_GEMINI_MODEL,
    fallback_models: list[str] | None = None,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    """Call Gemini across configured models (grounding first, JSON fallback second)."""
    models = [primary_model] + [m for m in (fallback_models or []) if m and m != primary_model]
    recent_exclusions = sorted(excluded_titles)[-25:]
    avoid_block = (
        "Avoid repeating any of these previously covered topics:\n- " + "\n- ".join(recent_exclusions)
        if recent_exclusions
        else "Pick a fresh, timely, high-engagement angle."
    )

    prompt = f"""You are a sharp social media editor creating a single-image Facebook Page post.

Content pillar:
{pillar}

{avoid_block}

Return ONLY a valid JSON object (no markdown fences) with these exact keys:
{{
  "topic_title": "Short specific title (6-12 words)",
  "pillar_badge": "SHORT UPPERCASE BADGE (1-3 words)",
  "card_headline": "Punchy headline for the 1080x1350 visual card (6-11 words, max 75 chars)",
  "card_subtext": "Crisp supporting takeaway for the card (14-26 words, max 160 chars)",
  "image_query": "2-4 word photography search phrase matching the topic mood",
  "hook": "Scroll-stopping Facebook opening line (1-2 sentences, conversational, no clickbait lies)",
  "body": "2-3 short, readable paragraphs with concrete insight or actionable takeaway (90-170 words total)",
  "cta": "One natural question inviting comments on Facebook",
  "hashtags": ["TagOne", "TagTwo", "TagThree", "TagFour"]
}}
"""

    errors: list[str] = []
    tried_models: set[str] = set()

    def _try_model(model_name: str) -> dict[str, Any] | None:
        tried_models.add(model_name)
        for grounded in (True, False):
            try:
                payload = _call_gemini_generate(
                    api_key,
                    model_name,
                    prompt,
                    use_search_grounding=grounded,
                    session=session,
                )
                raw_text, source_urls = _extract_gemini_text_and_sources(payload)
                parsed = _extract_json_object(raw_text)
                topic_title = str(parsed.get("topic_title") or "").strip()
                if not topic_title:
                    raise ValueError("Gemini JSON missing 'topic_title'.")
                if " ".join(topic_title.lower().split()) in excluded_titles:
                    raise ValueError(f"Gemini repeated an excluded topic: {topic_title}")

                parsed["_model_used"] = model_name
                parsed["_grounded"] = grounded
                parsed["_source_urls"] = source_urls
                return parsed
            except Exception as exc:
                safe_msg = redact_secret(str(exc), api_key)
                errors.append(f"{model_name} (grounded={grounded}): {safe_msg}")
        return None

    for model in models:
        result = _try_model(model)
        if result is not None:
            return result

    if any("HTTP 404" in err for err in errors):
        for discovered in discover_gemini_flash_models(api_key, session=session):
            if discovered not in tried_models:
                result = _try_model(discovered)
                if result is not None:
                    return result

    raise RuntimeError(
        "All Gemini generation attempts failed: " + " || ".join(errors[-6:])
    )


def _fetch_gemini_image(
    api_key: str,
    image_model: str,
    topic_title: str,
    image_query: str,
    *,
    session: requests.Session | None = None,
) -> Image.Image | None:
    if not image_model:
        return None
    url = f"{GEMINI_API_BASE}/{image_model}:generateContent"
    prompt = (
        f"Clean, moody editorial background photograph for a social card about: {topic_title}. "
        f"Visual theme: {image_query}. High contrast, dark atmospheric tones, NO text, NO letters, NO watermarks."
    )
    sess = session or requests.Session()
    try:
        resp = sess.post(
            url,
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=60,
        )
        if not resp.ok:
            return None
        data = resp.json()
        for cand in data.get("candidates", []):
            parts = cand.get("content", {}).get("parts", [])
            for part in parts:
                inline = part.get("inlineData") or part.get("inline_data")
                if isinstance(inline, dict) and inline.get("data"):
                    raw_bytes = base64.b64decode(inline["data"])
                    with Image.open(io.BytesIO(raw_bytes)) as img:
                        return img.convert("RGB")
    except Exception:
        return None
    return None


def _fetch_stock_photo(query: str, *, session: requests.Session | None = None) -> tuple[Image.Image | None, str]:
    sess = session or requests.Session()
    clean_query = (query or "technology abstract dark").strip()

    pexels_key = _env("PEXELS_API_KEY")
    if pexels_key:
        try:
            resp = sess.get(
                "https://api.pexels.com/v1/search",
                headers={"Authorization": pexels_key, "User-Agent": USER_AGENT},
                params={"query": clean_query, "per_page": 3, "orientation": "portrait"},
                timeout=20,
            )
            if resp.ok:
                photos = resp.json().get("photos") or []
                if photos:
                    src = photos[0].get("src", {})
                    img_url = src.get("large2x") or src.get("large") or src.get("original")
                    if img_url:
                        img_resp = sess.get(img_url, timeout=25)
                        if img_resp.ok:
                            with Image.open(io.BytesIO(img_resp.content)) as img:
                                return img.convert("RGB"), "pexels"
        except Exception:
            pass

    unsplash_key = _env("UNSPLASH_ACCESS_KEY")
    if unsplash_key:
        try:
            resp = sess.get(
                "https://api.unsplash.com/search/photos",
                headers={"Authorization": f"Client-ID {unsplash_key}", "User-Agent": USER_AGENT},
                params={"query": clean_query, "per_page": 3, "orientation": "portrait"},
                timeout=20,
            )
            if resp.ok:
                results = resp.json().get("results") or []
                if results:
                    img_url = results[0].get("urls", {}).get("regular")
                    if img_url:
                        img_resp = sess.get(img_url, timeout=25)
                        if img_resp.ok:
                            with Image.open(io.BytesIO(img_resp.content)) as img:
                                return img.convert("RGB"), "unsplash"
        except Exception:
            pass

    pixabay_key = _env("PIXABAY_API_KEY")
    if pixabay_key:
        try:
            resp = sess.get(
                "https://pixabay.com/api/",
                headers={"User-Agent": USER_AGENT},
                params={"key": pixabay_key, "q": clean_query, "per_page": 3, "image_type": "photo"},
                timeout=20,
            )
            if resp.ok:
                hits = resp.json().get("hits") or []
                if hits:
                    img_url = hits[0].get("largeImageURL")
                    if img_url:
                        img_resp = sess.get(img_url, timeout=25)
                        if img_resp.ok:
                            with Image.open(io.BytesIO(img_resp.content)) as img:
                                return img.convert("RGB"), "pixabay"
        except Exception:
            pass

    return None, "gradient"


def _create_gradient_background(seed_text: str) -> tuple[Image.Image, tuple[int, int, int]]:
    digest = hashlib.sha256(seed_text.encode("utf-8")).digest()
    top_rgb, bottom_rgb, accent_rgb = PALETTES[digest[0] % len(PALETTES)]

    bg = Image.new("RGB", (WIDTH, HEIGHT))
    draw = ImageDraw.Draw(bg)
    for y in range(HEIGHT):
        ratio = y / max(1, HEIGHT - 1)
        r = int(top_rgb[0] + (bottom_rgb[0] - top_rgb[0]) * ratio)
        g = int(top_rgb[1] + (bottom_rgb[1] - top_rgb[1]) * ratio)
        b = int(top_rgb[2] + (bottom_rgb[2] - top_rgb[2]) * ratio)
        draw.line([(0, y), (WIDTH, y)], fill=(r, g, b))

    # Subtle geometric glow rings for visual depth
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)
    ov_draw.ellipse(
        (WIDTH - 520, -140, WIDTH + 200, 580),
        fill=(accent_rgb[0], accent_rgb[1], accent_rgb[2], 38),
    )
    ov_draw.ellipse(
        (-220, HEIGHT - 540, 420, HEIGHT + 100),
        fill=(accent_rgb[0], accent_rgb[1], accent_rgb[2], 24),
    )
    combined = Image.alpha_composite(bg.convert("RGBA"), overlay).convert("RGB")
    return combined, accent_rgb


def _cover_crop(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    src_w, src_h = img.size
    scale = max(target_w / max(1, src_w), target_h / max(1, src_h))
    new_w = max(target_w, int(round(src_w * scale)))
    new_h = max(target_h, int(round(src_h * scale)))
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def _load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
        ]
    )
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def render_facebook_card(
    output_path: Path,
    *,
    badge: str,
    headline: str,
    subtext: str,
    brand_text: str = "",
    background_image: Image.Image | None = None,
) -> Path:
    """Render a 1080x1350 PNG visual card and verify dimensions and file size."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    gradient_bg, accent_rgb = _create_gradient_background(f"{badge}:{headline}")

    if background_image is not None:
        base = _cover_crop(background_image.convert("RGB"), WIDTH, HEIGHT)
        base = ImageEnhance.Brightness(base).enhance(0.62)
    else:
        base = gradient_bg

    # Apply dark bottom-weighted gradient scrim for crisp text legibility
    scrim = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    scrim_draw = ImageDraw.Draw(scrim)
    for y in range(HEIGHT):
        alpha = int(45 + 175 * (y / max(1, HEIGHT - 1)) ** 1.35)
        scrim_draw.line([(0, y), (WIDTH, y)], fill=(8, 12, 18, min(230, alpha)))

    canvas = Image.alpha_composite(base.convert("RGBA"), scrim).convert("RGB")
    draw = ImageDraw.Draw(canvas)

    margin_x = 84
    content_width = WIDTH - 2 * margin_x

    badge_font = _load_font(28, bold=True)
    headline_font = _load_font(62, bold=True)
    subtext_font = _load_font(34, bold=False)
    footer_font = _load_font(26, bold=True)

    # Top accent bar & pillar badge pill
    draw.rectangle((margin_x, 84, margin_x + 88, 92), fill=accent_rgb)
    badge_label = (badge or "DAILY INSIGHT").strip().upper()[:28]
    b_box = draw.textbbox((0, 0), badge_label, font=badge_font)
    pill_w = (b_box[2] - b_box[0]) + 44
    pill_h = (b_box[3] - b_box[1]) + 26
    pill_y = 122
    draw.rounded_rectangle(
        (margin_x, pill_y, margin_x + pill_w, pill_y + pill_h),
        radius=12,
        fill=accent_rgb,
    )
    draw.text((margin_x + 22, pill_y + 11), badge_label, font=badge_font, fill=(10, 16, 20))

    # Headline + subtext anchored cleanly in lower-middle editorial zone
    headline_lines = _wrap_text(draw, headline.strip(), headline_font, content_width)[:5]
    subtext_lines = _wrap_text(draw, subtext.strip(), subtext_font, content_width)[:5]

    headline_lh = 76
    subtext_lh = 46
    total_text_h = len(headline_lines) * headline_lh + 36 + len(subtext_lines) * subtext_lh
    start_y = max(320, HEIGHT - 180 - total_text_h)

    y = start_y
    for line in headline_lines:
        draw.text((margin_x, y), line, font=headline_font, fill=(248, 250, 252))
        y += headline_lh

    # Accent divider line
    y += 12
    draw.rectangle((margin_x, y, margin_x + 120, y + 6), fill=accent_rgb)
    y += 28

    for line in subtext_lines:
        draw.text((margin_x, y), line, font=subtext_font, fill=(203, 213, 225))
        y += subtext_lh

    # Footer bar
    footer_y = HEIGHT - 96
    draw.line([(margin_x, footer_y - 24), (WIDTH - margin_x, footer_y - 24)], fill=(51, 65, 85), width=2)
    left_footer = brand_text.strip() if brand_text.strip() else "DAILY BRIEF"
    draw.text((margin_x, footer_y), left_footer[:42], font=footer_font, fill=accent_rgb)

    canvas.save(output_path, format="PNG", optimize=True)

    # Verify saved PNG integrity, dimensions, and byte size
    file_size = output_path.stat().st_size
    if file_size <= 0 or file_size > MAX_FB_PHOTO_BYTES:
        raise RuntimeError(f"Rendered card has invalid size: {file_size} bytes")
    try:
        with Image.open(output_path) as check:
            if check.size != (WIDTH, HEIGHT):
                raise RuntimeError(f"Expected {(WIDTH, HEIGHT)}, got {check.size}")
    except UnidentifiedImageError as exc:
        raise RuntimeError(f"Rendered card is unreadable: {output_path}") from exc

    return output_path


def build_dry_run_draft(pillar: str) -> dict[str, Any]:
    badge = pillar.split(":", 1)[0].strip()[:24] or "AI FRONTIER"
    return {
        "topic_title": "Three-Prompt System for Cleaner Daily AI Outputs",
        "pillar_badge": badge,
        "card_headline": "Stop Writing One Giant Prompt. Split It Into Three.",
        "card_subtext": "Separate context, constraints, and review into three short steps for sharper answers.",
        "image_query": "minimal dark workspace",
        "hook": "Most weak AI answers happen because we cram context, formatting, and critique into a single prompt.",
        "body": (
            "Instead of asking for the final draft immediately, try a 3-step loop:\n\n"
            "1. Give the raw goal and audience first and ask for 3 possible angles.\n"
            "2. Pick one angle and lock in tone, length, and formatting rules.\n"
            "3. Ask the model to critique its own draft for fluff before you publish.\n\n"
            "The extra 30 seconds removes generic filler and gives you something people actually finish reading."
        ),
        "cta": "Do you iterate in steps or try to nail everything in one mega-prompt?",
        "hashtags": ["AIWorkflow", "ProductivityTips", "PromptEngineering", "TechTips"],
        "_model_used": "offline-dry-run",
        "_grounded": False,
        "_source_urls": [],
    }


def generate_content_package(
    *,
    dry_run: bool = False,
    content_file: Path = CONTENT_FILE,
    history_file: Path = CONTENT_HISTORY_FILE,
    ledger_file: Path = LEDGER_PATH,
    card_path: Path = CARD_PATH,
) -> dict[str, Any]:
    """Generate the Facebook post package and render its 1080x1350 visual card."""
    pillars = load_content_pillars()
    excluded = known_topic_titles(history_file, ledger_file)
    pillar = random.choice(pillars)
    brand_text = _env("POSTER_BRAND_TEXT")

    if dry_run:
        draft = build_dry_run_draft(pillar)
        bg_image = None
        image_source = "gradient"
    else:
        api_key = _env("GEMINI_API_KEY")
        if not api_key:
            raise SystemExit("GEMINI_API_KEY is required unless --dry-run is specified.")
        primary_model = _env("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
        fallbacks = [
            m.strip()
            for m in _env("GEMINI_FALLBACK_MODELS", DEFAULT_GEMINI_FALLBACK_MODELS).split(",")
            if m.strip()
        ]
        draft = generate_post_with_gemini(
            api_key,
            pillar,
            excluded,
            primary_model=primary_model,
            fallback_models=fallbacks,
        )
        bg_image = _fetch_gemini_image(
            api_key,
            _env("GEMINI_IMAGE_MODEL"),
            str(draft.get("topic_title") or ""),
            str(draft.get("image_query") or ""),
        )
        image_source = "gemini_image" if bg_image is not None else "gradient"
        if bg_image is None:
            bg_image, image_source = _fetch_stock_photo(str(draft.get("image_query") or ""))

    badge = str(draft.get("pillar_badge") or pillar.split(":", 1)[0]).strip().upper()
    headline = str(draft.get("card_headline") or draft.get("topic_title") or "Daily Insight").strip()
    subtext = str(draft.get("card_subtext") or "").strip()
    hook = str(draft.get("hook") or "").strip()
    body = str(draft.get("body") or "").strip()
    cta = str(draft.get("cta") or "").strip()
    hashtags = normalize_hashtags(draft.get("hashtags"))
    caption = assemble_facebook_caption(hook, body, cta, hashtags)

    rendered_path = render_facebook_card(
        card_path,
        badge=badge,
        headline=headline,
        subtext=subtext,
        brand_text=brand_text,
        background_image=bg_image,
    )

    try:
        rel_image_path = rendered_path.relative_to(ROOT).as_posix()
    except ValueError:
        rel_image_path = str(rendered_path)

    package = {
        "version": 1,
        "status": "generated_not_published",
        "dry_run": dry_run,
        "generated_at": utc_now(),
        "pillar": pillar,
        "source_topic": {
            "title": str(draft.get("topic_title") or headline).strip(),
            "model": draft.get("_model_used"),
            "grounded": bool(draft.get("_grounded")),
            "source_urls": list(draft.get("_source_urls") or []),
            "image_source": image_source,
        },
        "facebook": {
            "hook": hook,
            "body": body,
            "cta": cta,
            "hashtags": hashtags,
            "caption": caption,
            "card_headline": headline,
            "card_subtext": subtext,
            "pillar_badge": badge,
            "image_path": rel_image_path,
        },
    }

    content_file.parent.mkdir(parents=True, exist_ok=True)
    content_file.write_text(json.dumps(package, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if not dry_run:
        history = load_content_history(history_file)
        history.setdefault("topics", []).append(
            {
                "title": package["source_topic"]["title"],
                "pillar": badge,
                "generated_at": package["generated_at"],
            }
        )
        save_content_history(history, history_file)

    return package


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Facebook post copy and 1080x1350 visual card.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run offline with deterministic sample content and local gradient card.",
    )
    args = parser.parse_args()

    package = generate_content_package(dry_run=args.dry_run)
    print(
        f"Generated Facebook content package ({'DRY RUN' if args.dry_run else 'LIVE'}): "
        f"{package['source_topic']['title']}"
    )
    print(f"Card rendered to: {package['facebook']['image_path']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
