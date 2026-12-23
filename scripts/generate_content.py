"""Generate funny, interesting fact posts with real photography for LinkedIn and Instagram.

This module only generates local files. It has no social publishing or Cloudinary
integration. Use --dry-run for deterministic local rendering without API access.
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
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
PUBLISHING_DIR = ROOT / "data" / "publishing"
CONTENT_FILE = PUBLISHING_DIR / "latest_content.json"
CONTENT_HISTORY_FILE = PUBLISHING_DIR / "content_history.json"
LEDGER_FILE = PUBLISHING_DIR / "publishing_ledger.json"
CAROUSEL_DIR = PUBLISHING_DIR / "carousel"
POSTER_DIR = PUBLISHING_DIR / "poster"
POSTER_PATH = POSTER_DIR / "facebook_poster.png"
WIDTH, HEIGHT = 1080, 1350
MAX_IMAGE_BYTES = 10 * 1024 * 1024
PHOTO_USER_AGENT = "FacebookAutomation/2.0 (https://github.com/jayarajt150-creator/facebook-automation-cloud)"
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
DEFAULT_GEMINI_FALLBACK_MODELS = "gemini-3.5-flash-lite,gemini-3.5-flash"
INSTAGRAM_SOURCE_REPO = "jayarajt150-creator/social-media-automation-cloud"
INSTAGRAM_SYNC_DAYS_IST = {6, 1, 3}  # Python weekday(): Tue=1, Thu=3, Sun=6
INSTAGRAM_SYNC_MAX_AGE_HOURS = 36
INSTAGRAM_SYNC_WAIT_SECONDS = 240
IST_TZ = timezone(timedelta(hours=5, minutes=30))


def ist_now() -> datetime:
    """Return current time in India Standard Time (UTC+05:30)."""
    return datetime.now(IST_TZ)

CONTENT_PREFERENCES = [
    "FRESH DISCOVERIES: Recent 2025-2026 scientific breakthroughs, space discoveries, deep-ocean findings, and new studies that just surprised researchers",
    "MIND-BENDING FACTS: Surprising modern facts about the human body, physics, and current science that make people stop scrolling and send to a friend",
    "HUMAN PSYCHOLOGY: Modern brain quirks, cognitive illusions, and recent behavioural studies people immediately recognize in their daily lives",
    "NATURE & SPACE: Recent wildlife discoveries, James Webb and NASA space revelations, and jaw-dropping natural phenomena with vivid real numbers",
    "EVERYDAY SECRETS: Clever modern design details in today's technology, airports, cities, food, and everyday objects people walk past daily",
    "MODERN WORLD & MONEY: Surprising 2020s economic quirks, modern consumer psychology, and clever contemporary business facts",
]

TOP_PRIORITY_PILLARS = CONTENT_PREFERENCES[:2]
HIGH_PRIORITY_PILLARS = CONTENT_PREFERENCES[:4]

PILLAR_BADGE_LABELS = {
    "fresh discoveries: recent 2025-2026 scientific breakthroughs, space discoveries, deep-ocean findings, and new studies that just surprised researchers": "FRESH DISCOVERIES",
    "fresh discoveries": "FRESH DISCOVERIES",
    "mind-bending facts: surprising modern facts about the human body, physics, and current science that make people stop scrolling and send to a friend": "MIND-BENDING FACTS",
    "mind-bending facts": "MIND-BENDING FACTS",
    "human psychology: modern brain quirks, cognitive illusions, and recent behavioural studies people immediately recognize in their daily lives": "HUMAN PSYCHOLOGY",
    "human psychology": "HUMAN PSYCHOLOGY",
    "nature & space: recent wildlife discoveries, james webb and nasa space revelations, and jaw-dropping natural phenomena with vivid real numbers": "NATURE & SPACE",
    "nature & space": "NATURE & SPACE",
    "everyday secrets: clever modern design details in today's technology, airports, cities, food, and everyday objects people walk past daily": "EVERYDAY SECRETS",
    "everyday secrets": "EVERYDAY SECRETS",
    "modern world & money: surprising 2020s economic quirks, modern consumer psychology, and clever contemporary business facts": "MODERN WORLD & MONEY",
    "modern world & money": "MODERN WORLD & MONEY",
    "weird facts": "MIND-BENDING FACTS",
    "brain glitches": "HUMAN PSYCHOLOGY",
    "brand chaos": "MODERN WORLD & MONEY",
}

PILLAR_FOOTER_TAGS = {
    "FRESH DISCOVERIES": "NEW DISCOVERY",
    "MIND-BENDING FACTS": "TRUE FACT",
    "HUMAN PSYCHOLOGY": "BRAIN QUIRK",
    "NATURE & SPACE": "WILD WORLD",
    "EVERYDAY SECRETS": "HIDDEN DETAIL",
    "MODERN WORLD & MONEY": "MODERN FACT",
}

PILLAR_FALLBACK_QUERIES = {
    "AI FRONTIER": "futuristic ai workspace neon dark",
    "TREND RADAR": "smartphone neon social media",
    "TECH TIPS & TRICKS": "smartphone laptop desk dark",
    "AI TOOLBOX": "futuristic technology neon desk",
    "VIRAL MEMES": "neon arcade funny retro",
    "BRAIN GLITCHES": "abstract neon light brain",
    "BRAND CHAOS": "neon billboard city night",
    "WEIRD FACTS": "vintage museum curiosity",
    "DIGITAL HACKS": "laptop workspace neon dark",
    "GAMING LORE": "gaming controller neon dark",
    "MARKETING PSYCHOLOGY": "neon store window night",
}

LIVE_RSS_FEEDS = (
    ("ScienceDaily Top", "https://www.sciencedaily.com/rss/top/science.xml"),
    ("Live Science", "https://www.livescience.com/feeds/all"),
    ("Phys.org Science", "https://phys.org/rss-feed/"),
    ("NASA Breaking News", "https://www.nasa.gov/rss/dyn/breaking_news.rss"),
    ("Smithsonian Smart News", "https://www.smithsonianmag.com/rss/smart-news/"),
    ("Quanta Magazine", "https://api.quantamagazine.org/feed/"),
)

TOP_AI_KEYWORDS = (
    "claude",
    "anthropic",
    "claude skill",
    "openai",
    "chatgpt",
    "gemini",
)

BANNED_OVERDONE_TOPICS = (
    "npc streaming",
    "ice cream so good",
    "back tap",
    "secret iphone button",
    "great emu war",
    "pepsi briefly owned",
    "pepsi navy",
    "corrupted blood",
    "cows have best friends",
    "notebooklm",
    "ctrl shift t",
    "google gravity",
    "do a barrel roll",
)

BANNED_SLOP_PHRASES = (
    "fever dream",
    "absolute caveman",
    "peak laziness",
    "simulation is broken",
    "final boss",
    "aliens fly",
    "game-changer",
    "game changer",
    "buckle up",
    "welcome to the",
    "i am completely here for it",
    "thank me later",
    "mind-blowing",
    "mind blown",
    "like a secret agent",
    "feel like a hacker",
)

BANNED_ENGAGEMENT_BAIT = (
    "like if you agree",
    "like this post",
    "tag a friend",
    "tag 3 friends",
    "tag someone",
    "comment yes",
    "drop a heart",
    "share this post",
    "share if you agree",
    "follow for more",
)

PRACTICAL_PILLARS = {"AI FRONTIER", "AI TOOLBOX", "TECH TIPS & TRICKS", "DIGITAL HACKS"}

BRAND_VISUAL_REGISTRY = (
    {
        "keywords": ("claude", "anthropic"),
        "brand_name": "Claude",
        "person": "Dario Amodei",
        "wikimedia_logo": "File:Claude AI symbol.svg",
        "domain": "claude.ai",
        "badge_bg": (250, 246, 240),
    },
    {
        "keywords": ("openai", "chatgpt"),
        "brand_name": "OpenAI",
        "person": "Sam Altman",
        "wikimedia_logo": "File:ChatGPT-Logo.svg",
        "domain": "openai.com",
        "badge_bg": (255, 255, 255),
    },
    {
        "keywords": ("gemini", "google"),
        "brand_name": "Google Gemini",
        "person": "Sundar Pichai",
        "wikimedia_logo": "File:Google Gemini icon 2025.svg",
        "domain": "gemini.google.com",
        "badge_bg": (238, 244, 255),
    },
    {
        "keywords": ("nvidia",),
        "brand_name": "NVIDIA",
        "person": "Jensen Huang",
        "wikimedia_logo": "File:Nvidia logo.svg",
        "domain": "nvidia.com",
        "badge_bg": (118, 185, 0),
    },
    {
        "keywords": ("apple", "iphone", "ios"),
        "brand_name": "Apple",
        "person": "Tim Cook",
        "wikimedia_logo": "File:Apple logo black.svg",
        "domain": "apple.com",
        "badge_bg": (255, 255, 255),
    },
    {
        "keywords": ("meta", "llama"),
        "brand_name": "Meta",
        "person": "Mark Zuckerberg",
        "wikimedia_logo": "File:Meta_Platforms_Inc._logo_(cropped).svg",
        "domain": "meta.com",
        "badge_bg": (255, 255, 255),
    },
    {
        "keywords": ("microsoft", "copilot", "windows"),
        "brand_name": "Microsoft",
        "person": "Satya Nadella",
        "wikimedia_logo": "File:Microsoft_logo.svg",
        "domain": "microsoft.com",
        "badge_bg": (255, 255, 255),
    },
    {
        "keywords": ("xai", "grok"),
        "brand_name": "xAI",
        "person": "Elon Musk",
        "wikimedia_logo": "File:XAI_Logo.svg",
        "domain": "x.ai",
        "badge_bg": (255, 255, 255),
    },
    {
        "keywords": ("tesla",),
        "brand_name": "Tesla",
        "person": "Elon Musk",
        "wikimedia_logo": "File:Tesla_logo.png",
        "domain": "tesla.com",
        "badge_bg": (255, 255, 255),
    },
    {
        "keywords": ("whatsapp",),
        "brand_name": "WhatsApp",
        "person": "",
        "wikimedia_logo": "File:WhatsApp.svg",
        "domain": "whatsapp.com",
        "badge_bg": (37, 211, 102),
    },
    {
        "keywords": ("instagram",),
        "brand_name": "Instagram",
        "person": "",
        "wikimedia_logo": "File:Instagram_logo_2022.svg",
        "domain": "instagram.com",
        "badge_bg": (255, 255, 255),
    },
    {
        "keywords": ("youtube",),
        "brand_name": "YouTube",
        "person": "",
        "wikimedia_logo": "File:YouTube_full-color_icon_(2017).svg",
        "domain": "youtube.com",
        "badge_bg": (255, 255, 255),
    },
    {
        "keywords": ("chrome",),
        "brand_name": "Chrome",
        "person": "Sundar Pichai",
        "wikimedia_logo": "File:Google_Chrome_icon_(February_2022).svg",
        "domain": "google.com",
        "badge_bg": (255, 255, 255),
    },
    {
        "keywords": ("android",),
        "brand_name": "Android",
        "person": "",
        "wikimedia_logo": "File:Android_robot.svg",
        "domain": "android.com",
        "badge_bg": (255, 255, 255),
    },
    {
        "keywords": ("tiktok",),
        "brand_name": "TikTok",
        "person": "",
        "wikimedia_logo": "File:TikTok_logo.svg",
        "domain": "tiktok.com",
        "badge_bg": (255, 255, 255),
    },
    {
        "keywords": ("spotify",),
        "brand_name": "Spotify",
        "person": "",
        "wikimedia_logo": "File:Spotify_icon.svg",
        "domain": "spotify.com",
        "badge_bg": (255, 255, 255),
    },
)

_OFF_BRAND_FEED_TERMS = (
    "killed",
    "murder",
    "dead",
    "war",
    "election",
    "earnings",
    "quarterly",
    "layoff",
    "lawsuit",
    "obituary",
    "who is hiring",
    "stock price",
    "violent",
    "violence",
    "threat",
    "threats",
    "self-harm",
    "suicide",
    "abuse",
    "child safety",
    "extremism",
    "harassment",
    "safety intervention",
    "safety interventions",
)

EDITORIAL_THEMES = [
    {
        "name": "emerald_editorial",
        "layout": "magazine_hero",
        "bg": "#06080A",
        "bg_rgb": (6, 8, 10),
        "card_rgba": (10, 14, 18, 212),
        "card_body": "#0C1117",
        "outline": "#26323D",
        "accent": "#10E893",
        "accent_rgb": (16, 232, 147),
        "secondary_rgb": (14, 165, 233),
        "accent_text": "#04140D",
        "title": "#FFFFFF",
        "body": "#F1F5F9",
        "muted": "#CBD5E1",
        "footer_tag": "WAIT, REALLY?",
    },
    {
        "name": "solar_gold",
        "layout": "cinematic_frame",
        "bg": "#090806",
        "bg_rgb": (9, 8, 6),
        "card_rgba": (16, 13, 9, 214),
        "card_body": "#14100C",
        "outline": "#382E22",
        "accent": "#FBBF24",
        "accent_rgb": (251, 191, 36),
        "secondary_rgb": (249, 115, 22),
        "accent_text": "#1A1002",
        "title": "#FFFFFF",
        "body": "#F5F5F4",
        "muted": "#D6D3D1",
        "footer_tag": "DAILY RABBIT HOLE",
    },
    {
        "name": "coral_pop",
        "layout": "bold_split",
        "bg": "#0A0608",
        "bg_rgb": (10, 6, 8),
        "card_rgba": (19, 11, 15, 214),
        "card_body": "#160E12",
        "outline": "#3D2530",
        "accent": "#FB7185",
        "accent_rgb": (251, 113, 133),
        "secondary_rgb": (244, 63, 94),
        "accent_text": "#1E050A",
        "title": "#FFFFFF",
        "body": "#FAF5F7",
        "muted": "#D8C2CB",
        "footer_tag": "TRUE STORY",
    },
    {
        "name": "electric_sky",
        "layout": "magazine_hero",
        "bg": "#050811",
        "bg_rgb": (5, 8, 17),
        "card_rgba": (10, 16, 30, 212),
        "card_body": "#0C1324",
        "outline": "#23324D",
        "accent": "#38BDF8",
        "accent_rgb": (56, 189, 248),
        "secondary_rgb": (99, 102, 241),
        "accent_text": "#03121E",
        "title": "#FFFFFF",
        "body": "#F1F5F9",
        "muted": "#CBD5E1",
        "footer_tag": "MIND BLOWN",
    },
    {
        "name": "violet_hype",
        "layout": "cinematic_frame",
        "bg": "#07060F",
        "bg_rgb": (7, 6, 15),
        "card_rgba": (15, 13, 28, 214),
        "card_body": "#110F21",
        "outline": "#322D52",
        "accent": "#C084FC",
        "accent_rgb": (192, 132, 252),
        "secondary_rgb": (56, 189, 248),
        "accent_text": "#130721",
        "title": "#FFFFFF",
        "body": "#F3F0FA",
        "muted": "#C9C2DF",
        "footer_tag": "FUN FACT FILE",
    },
    {
        "name": "lime_spark",
        "layout": "bold_split",
        "bg": "#060905",
        "bg_rgb": (6, 9, 5),
        "card_rgba": (12, 18, 10, 214),
        "card_body": "#0F150D",
        "outline": "#2A3A24",
        "accent": "#A3E635",
        "accent_rgb": (163, 230, 53),
        "secondary_rgb": (16, 185, 129),
        "accent_text": "#0B1402",
        "title": "#FFFFFF",
        "body": "#F2F7F0",
        "muted": "#C6D3C1",
        "footer_tag": "NO WAY THAT'S REAL",
    },
]

NEWS_THEME = EDITORIAL_THEMES[0]


def get_theme(topic_title: str = "", day_seed: str | None = None) -> dict[str, Any]:
    """Select a unique theme + layout deterministically for each day/topic."""
    seed_day = (day_seed or datetime.now(timezone.utc).strftime("%Y-%m-%d")).strip()
    digest = hashlib.sha256(f"{seed_day}|{topic_title.strip().lower()}".encode("utf-8")).digest()
    index = int.from_bytes(digest[:4], "big") % len(EDITORIAL_THEMES)
    return EDITORIAL_THEMES[index]


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _normalize_topic_title(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()


def collect_used_topics(
    history: list[dict], ledger: dict[str, Any] | None = None
) -> tuple[set[str], list[str], list[str]]:
    """Collect normalized used titles, recent raw titles, and recent pillars."""
    used: set[str] = set()
    recent_titles: list[str] = []
    recent_pillars: list[str] = []
    seen_recent: set[str] = set()

    def _add_entry(title: Any, pillar: Any = None) -> None:
        if not isinstance(title, str) or not title.strip():
            return
        clean = title.strip()
        norm = _normalize_topic_title(clean)
        if norm:
            used.add(norm)
            if norm not in seen_recent:
                seen_recent.add(norm)
                recent_titles.append(clean)
        if isinstance(pillar, str) and pillar.strip():
            recent_pillars.append(pillar.strip())

    for item in history:
        if isinstance(item, dict):
            _add_entry(item.get("topic_title", item.get("title", "")), item.get("content_pillar"))

    if isinstance(ledger, dict) and isinstance(ledger.get("items"), dict):
        for item in ledger["items"].values():
            if isinstance(item, dict):
                _add_entry(item.get("source_topic", ""))

    return used, recent_titles[-50:], recent_pillars[-6:]


_TITLE_STOP_WORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "into", "your",
    "just", "how", "why", "what", "are", "was", "were", "has", "have",
    "about", "new", "now", "can", "all", "you", "its", "not", "out",
})


def _normalize_url(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw.startswith(("http://", "https://")):
        return ""
    parsed = urllib.parse.urlsplit(raw)
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    return f"{netloc}{path}" if netloc else ""


def collect_used_urls(history: list[dict], ledger: dict[str, Any] | None = None) -> set[str]:
    """Collect normalized article URLs already covered in topic history or publishing ledger."""
    urls: set[str] = set()

    def _add_urls(container: Any) -> None:
        if not isinstance(container, list):
            return
        for raw_url in container:
            norm = _normalize_url(raw_url)
            if norm:
                urls.add(norm)

    for item in history:
        if isinstance(item, dict):
            _add_urls(item.get("source_urls"))

    if isinstance(ledger, dict) and isinstance(ledger.get("items"), dict):
        for item in ledger["items"].values():
            if isinstance(item, dict):
                _add_urls(item.get("source_urls"))

    return urls


def _title_keywords(norm_title: str) -> set[str]:
    return {
        word
        for word in norm_title.split()
        if len(word) >= 3 and word not in _TITLE_STOP_WORDS
    }


def _is_near_duplicate_title(candidate_norm: str, used_titles: set[str]) -> bool:
    if not candidate_norm:
        return True
    if candidate_norm in used_titles:
        return True
    cand_kw = _title_keywords(candidate_norm)
    if len(cand_kw) < 3:
        return False
    for used_norm in used_titles:
        used_kw = _title_keywords(used_norm)
        if len(used_kw) < 3:
            continue
        overlap = len(cand_kw & used_kw) / min(len(cand_kw), len(used_kw))
        if overlap >= 0.65:
            return True
    return False


def filter_fresh_live_signals(
    signals: list[dict[str, str]],
    used_titles: set[str],
    used_urls: set[str],
) -> list[dict[str, str]]:
    """Drop live signals whose URL or topic was already covered."""
    fresh: list[dict[str, str]] = []
    for sig in signals:
        norm_url = _normalize_url(sig.get("url"))
        norm_title = _normalize_topic_title(sig.get("title"))
        if norm_url and norm_url in used_urls:
            continue
        if norm_title and _is_near_duplicate_title(norm_title, used_titles):
            continue
        fresh.append(sig)
    return fresh


def _normalize_pillar_key(value: str) -> str:
    return value.split(":", 1)[0].strip().casefold()


def pick_preferred_pillars(recent_pillars: list[str] | None = None, day_seed: str | None = None) -> list[str]:
    """Rotate daily categories with 3x weight for top priority and 2x for high priority."""
    recent_norm = {
        _normalize_pillar_key(p)
        for p in (recent_pillars or [])
        if isinstance(p, str) and p.strip()
    }
    fresh_top = [p for p in TOP_PRIORITY_PILLARS if _normalize_pillar_key(p) not in recent_norm]
    fresh_high = [
        p for p in HIGH_PRIORITY_PILLARS
        if p not in TOP_PRIORITY_PILLARS and _normalize_pillar_key(p) not in recent_norm
    ]
    fresh_standard = [
        p for p in CONTENT_PREFERENCES
        if p not in HIGH_PRIORITY_PILLARS and _normalize_pillar_key(p) not in recent_norm
    ]
    weighted_pool = (fresh_top * 3) + (fresh_high * 2) + fresh_standard
    if len({_normalize_pillar_key(p) for p in weighted_pool}) < 3:
        other_high = [p for p in HIGH_PRIORITY_PILLARS if p not in TOP_PRIORITY_PILLARS]
        standard = [p for p in CONTENT_PREFERENCES if p not in HIGH_PRIORITY_PILLARS]
        weighted_pool = (list(TOP_PRIORITY_PILLARS) * 3) + (other_high * 2) + standard
    if day_seed is not None:
        seed_key = day_seed.strip()
    else:
        run_salt = os.getenv("GITHUB_RUN_ID") or os.urandom(4).hex()
        seed_key = f"{datetime.now(timezone.utc).strftime('%Y-%m-%d')}|{run_salt}"
    offset = int.from_bytes(hashlib.sha256(seed_key.encode("utf-8")).digest()[:4], "big") % len(weighted_pool)
    rotated = weighted_pool[offset:] + weighted_pool[:offset]
    picks: list[str] = []
    seen: set[str] = set()
    for pillar in rotated:
        key = _normalize_pillar_key(pillar)
        if key not in seen:
            seen.add(key)
            picks.append(pillar)
        if len(picks) == 3:
            break
    return picks


def parse_rss_feed_items(xml_bytes: bytes, source_name: str, limit: int = 5) -> list[dict[str, str]]:
    """Parse RSS or Atom XML into clean live trend items, skipping off-brand/tragedy news."""
    if not xml_bytes or limit <= 0:
        return []
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return []

    atom_ns = "{http://www.w3.org/2005/Atom}"
    raw_items: list[tuple[str, str]] = []

    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if title and link.startswith("https://"):
            raw_items.append((title, link))

    if not raw_items:
        for entry in root.findall(f".//{atom_ns}entry"):
            title = (entry.findtext(f"{atom_ns}title") or "").strip()
            link = ""
            for link_el in entry.findall(f"{atom_ns}link"):
                href = (link_el.attrib.get("href") or "").strip()
                rel = (link_el.attrib.get("rel") or "alternate").strip()
                if href.startswith("https://") and rel in ("alternate", ""):
                    link = href
                    break
            if title and link:
                raw_items.append((title, link))

    results: list[dict[str, str]] = []
    for title, url in raw_items:
        clean_title = " ".join(title.split())
        lower_title = clean_title.casefold()
        if any(re.search(rf"(?<![a-z0-9]){re.escape(bad)}(?![a-z0-9])", lower_title) for bad in _OFF_BRAND_FEED_TERMS):
            continue
        results.append({"source": source_name, "title": clean_title, "url": url})
        if len(results) >= limit:
            break
    return results


def fetch_hacker_news_signals(limit: int = 6) -> list[dict[str, str]]:
    """Fetch top current non-hiring, non-politics Hacker News links."""
    signals: list[dict[str, str]] = []
    try:
        req = urllib.request.Request(
            "https://hacker-news.firebaseio.com/v0/topstories.json",
            headers={"User-Agent": PHOTO_USER_AGENT, "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            story_ids = json.loads(resp.read().decode("utf-8"))
        if not isinstance(story_ids, list):
            return []
        for sid in story_ids[:15]:
            if not isinstance(sid, int):
                continue
            item_req = urllib.request.Request(
                f"https://hacker-news.firebaseio.com/v0/item/{sid}.json",
                headers={"User-Agent": PHOTO_USER_AGENT, "Accept": "application/json"},
            )
            with urllib.request.urlopen(item_req, timeout=4) as item_resp:
                item = json.loads(item_resp.read().decode("utf-8"))
            if not isinstance(item, dict):
                continue
            title = " ".join(str(item.get("title") or "").split())
            url = str(item.get("url") or "").strip()
            if not title or not url.startswith("https://"):
                continue
            lower = title.casefold()
            if any(re.search(rf"(?<![a-z0-9]){re.escape(bad)}(?![a-z0-9])", lower) for bad in _OFF_BRAND_FEED_TERMS):
                continue
            signals.append({"source": "Hacker News", "title": title, "url": url})
            if len(signals) >= limit:
                break
    except Exception:
        return signals
    return signals


def prioritize_ai_signals(
    signals: list[dict[str, str]],
    *,
    shuffle_tiers: bool = False,
) -> list[dict[str, str]]:
    """Put Claude, Anthropic, Claude Skills, OpenAI, ChatGPT, and Gemini signals first."""
    def _is_top_ai(entry: dict[str, str]) -> bool:
        text = f"{entry.get('title', '')} {entry.get('source', '')}".casefold()
        return any(kw in text for kw in TOP_AI_KEYWORDS)

    ai_items = [entry for entry in signals if _is_top_ai(entry)]
    other_items = [entry for entry in signals if not _is_top_ai(entry)]
    if shuffle_tiers:
        rng = random.SystemRandom()
        rng.shuffle(ai_items)
        rng.shuffle(other_items)
    return ai_items + other_items


def fetch_live_trend_signals(max_items: int = 18) -> list[dict[str, str]]:
    """Fetch fresh real-world trend, launch, and AI signals without extra API keys."""
    collected: list[dict[str, str]] = []
    seen_titles: set[str] = set()
    pool_limit = max(max_items + 6, 24)

    def _add(entry: dict[str, str]) -> None:
        norm = _normalize_topic_title(entry.get("title", ""))
        if not norm or norm in seen_titles:
            return
        seen_titles.add(norm)
        collected.append(entry)

    for entry in fetch_hacker_news_signals(limit=6):
        _add(entry)
        if len(collected) >= pool_limit:
            break

    for source_name, feed_url in LIVE_RSS_FEEDS:
        if len(collected) >= pool_limit:
            break
        try:
            req = urllib.request.Request(
                feed_url,
                headers={"User-Agent": PHOTO_USER_AGENT, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                raw = resp.read(256 * 1024)
            for entry in parse_rss_feed_items(raw, source_name, limit=3):
                _add(entry)
                if len(collected) >= pool_limit:
                    break
        except Exception:
            continue

    prioritized = prioritize_ai_signals(collected, shuffle_tiers=True)[:max_items]
    print(f"Fetched {len(prioritized)} live trend/tech signals.")
    return prioritized


def build_topic_prompt(
    history_titles: list[str],
    recent_pillars: list[str] | None = None,
    retry_reason: str | None = None,
    live_signals: list[dict[str, str]] | None = None,
) -> str:
    spotlight_pillars = pick_preferred_pillars(recent_pillars)
    today_str = datetime.now(timezone.utc).strftime("%B %d, %Y")
    lines = [
        f"Today's date is {today_str}. Pick ONE genuinely fascinating, 100% real, MODERN & RECENT INTERESTING FACT (from 2024-2026 discoveries, current-day science/space/nature/psychology, or modern everyday life) optimized for high organic reach on Facebook.",
        "RECENCY REQUIREMENT (CRITICAL): NEVER pick old history trivia from the 1800s, 1900s, 1930s, 1950s, or decades-old textbook facts (no 1904 Olympics, no 1938 lawsuits/cookies, no 1990s/2000s classic psychology textbook anecdotes). Keep every fact FRESH, contemporary, and grounded in today's world or recent 2024-2026 studies and discoveries.",
        "Facebook reach strategy: prioritize 'wait, they just discovered that?' or 'wait, is that really true today?' facts that trigger long dwell time, private Messenger/Story shares to friends and family, and thoughtful real-life comments.",
        "NEVER pick overdone internet clichés such as: Great Emu War, Pepsi navy, WoW Corrupted Blood, Cows Have Best Friends, honey never spoils, octopuses have three hearts, bananas are berries, sharks are older than trees, Cleopatra/pyramids, or Oxford University/Aztecs.",
        "Do NOT pick software/AI product release news (like ChatGPT/OpenAI/Claude updates) — keep Facebook focused on universal, conversation-sparking modern discoveries and real-world facts anyone can enjoy and share.",
        "Every fact MUST have real, verifiable specifics (exact institutions, places, years, species, studies, or concrete numbers).",
        "Top-priority categories:",
    ]
    if live_signals:
        lines.append("TODAY'S LIVE SCIENCE, SPACE & DISCOVERY SIGNALS (STRONGLY PREFER picking the most surprising, shareable fact from this fresh list and include its exact URL in source_urls):")
        for sig in live_signals[:12]:
            src = sig.get("source", "News")
            title_s = sig.get("title", "")
            url_s = sig.get("url", "")
            lines.append(f"- [{src}] {title_s} ({url_s})")
    for pref in TOP_PRIORITY_PILLARS:
        lines.append(f"- [TOP PRIORITY] {pref}")
    lines.append("High-priority categories:")
    for pref in HIGH_PRIORITY_PILLARS:
        if pref not in TOP_PRIORITY_PILLARS:
            lines.append(f"- [HIGH PRIORITY] {pref}")
    lines.append("Additional categories:")
    for pref in CONTENT_PREFERENCES:
        if pref not in HIGH_PRIORITY_PILLARS:
            lines.append(f"- {pref}")
    lines.append(
        "Today's spotlight categories (pick one of these for variety): "
        + "; ".join(spotlight_pillars)
    )
    if recent_pillars:
        lines.append("Avoid repeating these recently used categories: " + ", ".join(recent_pillars[-3:]))
    lines.extend([
        "Do not repeat any previously used title.",
        "Set content_pillar to the exact category name you chose (e.g. 'FRESH DISCOVERIES', 'MIND-BENDING FACTS', 'HUMAN PSYCHOLOGY', 'NATURE & SPACE', 'EVERYDAY SECRETS', or 'MODERN WORLD & MONEY').",
        "Return ONLY a JSON object with keys: content_pillar, title, why_now, key_takeaways, suggested_angle, hook, image_search_query, featured_person, brand_name, brand_domain, source_urls.",
        "featured_person: leave as '' unless the fact is specifically about one famous historical or public figure.",
        "brand_name: leave as '' unless the fact is specifically about one well-known brand.",
        "brand_domain: leave as '' unless brand_name is set.",
        "key_takeaways must be a list of 2 to 4 concrete, verifiable facts, numbers, dates, or mechanisms.",
        "hook must be a curiosity-gap opening line (6-11 words, no trailing period) that makes Facebook scrollers stop immediately.",
        "image_search_query must be 2 to 3 concrete visual nouns for clean stock photography (examples: 'honeycomb bees macro', 'deep ocean jellyfish', 'ancient roman cobblestones', 'vintage pocket watch', 'coffee beans roasted'). Avoid abstract concepts, people speaking, or event names.",
        "source_urls must be a list of https:// URLs (or an empty list [] if none).",
    ])
    if history_titles:
        lines.append("Previously used titles (do not repeat):")
        for title in history_titles:
            if isinstance(title, str) and title.strip():
                lines.append(f"- {title.strip()}")
    else:
        lines.append("Previously used titles (do not repeat): none")
    if retry_reason:
        lines.append(f"Previous attempt failed validation: {retry_reason}. Fix this and return valid JSON.")
    lines.append("Return valid JSON only.")
    return "\n".join(lines)


def _validate_topic(
    topic: Any,
    used_titles: set[str],
    used_urls: set[str] | None = None,
) -> dict[str, Any]:
    if not isinstance(topic, dict):
        raise ValueError("Generated topic must be a JSON object.")

    required = [
        "content_pillar",
        "title",
        "why_now",
        "key_takeaways",
        "suggested_angle",
        "hook",
        "source_urls",
    ]
    missing = [key for key in required if key not in topic]
    if missing:
        raise ValueError(f"Generated topic missing required keys: {', '.join(missing)}")

    title = topic.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Generated topic title must be a non-empty string.")
    normalized_title = _normalize_topic_title(title)
    if _is_near_duplicate_title(normalized_title, used_titles):
        raise ValueError("Generated topic title repeats or closely duplicates a previously used title.")
    if any(banned in normalized_title for banned in BANNED_OVERDONE_TOPICS):
        raise ValueError("Generated topic is an overdone cliché; pick a fresher, less-known topic.")

    for key in ("hook", "suggested_angle", "why_now", "content_pillar"):
        value = topic.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Generated topic field '{key}' must be a non-empty string.")

    if not isinstance(topic.get("image_search_query"), str) or not topic["image_search_query"].strip():
        topic["image_search_query"] = " ".join(re.findall(r"[A-Za-z0-9]+", title)[:4])
    for opt_str_key in ("featured_person", "brand_name", "brand_domain"):
        val = topic.get(opt_str_key)
        topic[opt_str_key] = val.strip() if isinstance(val, str) else ""

    key_takeaways = topic.get("key_takeaways")
    if not isinstance(key_takeaways, list) or not (2 <= len(key_takeaways) <= 4):
        raise ValueError("Generated topic key_takeaways must be a list of 2 to 4 strings.")
    if any(not isinstance(item, str) or not item.strip() for item in key_takeaways):
        raise ValueError("Generated topic key_takeaways must contain only non-empty strings.")

    source_urls = topic.get("source_urls")
    if not isinstance(source_urls, list):
        raise ValueError("Generated topic source_urls must be a list.")
    if any(not isinstance(item, str) or not item.startswith("https://") for item in source_urls):
        raise ValueError("Generated topic source_urls must contain only https:// URLs.")
    if used_urls and any(_normalize_url(u) in used_urls for u in source_urls):
        raise ValueError("Generated topic source_urls repeats a previously covered article URL.")

    return topic


def configured_gemini_models(primary_model: str) -> list[str]:
    fallbacks_raw = os.getenv("GEMINI_FALLBACK_MODELS", "").strip() or DEFAULT_GEMINI_FALLBACK_MODELS
    candidates = [primary_model.strip()] + [
        item.strip() for item in fallbacks_raw.split(",") if item.strip()
    ]
    seen: set[str] = set()
    return [m for m in candidates if m and not (m in seen or seen.add(m))]


def select_topic(
    history: list[dict],
    api_key: str,
    model: str,
    *,
    ledger: dict[str, Any] | None = None,
    max_attempts: int = 3,
    live_signals: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    used, recent_titles, recent_pillars = collect_used_topics(history, ledger)
    used_urls = collect_used_urls(history, ledger)
    fresh_signals = (
        filter_fresh_live_signals(live_signals, used, used_urls)
        if live_signals
        else live_signals
    )
    last_error: Exception | None = None
    retry_reason: str | None = None

    for attempt in range(1, max_attempts + 1):
        prompt = build_topic_prompt(
            recent_titles,
            recent_pillars,
            retry_reason=retry_reason,
            live_signals=fresh_signals,
        )
        try:
            topic = _post_gemini(
                api_key,
                model,
                prompt,
                use_search_grounding=False,
            )
            return _validate_topic(topic, used, used_urls=used_urls)
        except ValueError as exc:
            last_error = exc
            retry_reason = str(exc)
            if attempt < max_attempts:
                print(f"Topic validation failed (attempt {attempt}/{max_attempts}): {exc}; retrying.")
                continue
            raise

    assert last_error is not None
    raise last_error


def build_prompt(topic: dict, retry_reason: str | None = None) -> str:
    payload: dict[str, Any] = {
        "task": "Turn this interesting fact into a high-reach single-poster Facebook post (NO carousel slides) engineered for dwell time, private Messenger/Story shares, and genuine comment conversation.",
        "source_topic": topic,
        "audience": "curious everyday Facebook readers who stop for surprising real-world facts, forward them to friends/family in Messenger, and love sharing personal reactions in the comments",
        "content_preferences": CONTENT_PREFERENCES,
        "voice": "clear, conversational, vivid, and smart — like a great storyteller sharing a verified fact over coffee; zero cringe hype, zero corporate jargon, zero clickbait lies",
        "requirements": [
            "FACEBOOK REACH OPTIMIZATION (Andromeda): Write to maximize (1) dwell time via a sharp curiosity-gap hook and scannable 3-paragraph payoff, (2) private shares via verifiable surprising specifics, and (3) meaningful comment conversations via a relatable open-ended question.",
            "NO ENGAGEMENT BAIT (algorithm penalty): NEVER write 'Like if you agree', 'Tag a friend', 'Comment YES', 'Share this post', 'Drop a heart', or 'Follow for more'.",
            "NO OUTBOUND LINKS (algorithm penalty): NEVER include any URL, website address, or 'https://' inside facebook.hook, facebook.body, or facebook.cta.",
            "NO AI SLOP: Never use 'fever dream', 'game-changer', 'buckle up', 'mind-blowing', 'welcome to the', 'thank me later', or 'feel like a hacker'.",
            "SINGLE POSTER ONLY: Do NOT reference slides, carousels, or swiping.",
            "CONCRETE SPECIFICITY: Include real names, dates, places, studies, or exact numbers so readers immediately trust and share the fact.",
            "facebook.hook: 6-10 punchy curiosity-gap words with NO trailing period (this renders big on the 1080x1350 poster).",
            "facebook.highlight: 2-4 exact consecutive words from facebook.hook to highlight in the accent color.",
            "facebook.body: 3 tight, vivid, easy-to-scan paragraphs separated by \\n\\n (total 300 to 560 characters): paragraph 1 = the surprising core fact with real specifics, paragraph 2 = how/why it actually works or happened, paragraph 3 = the memorable real-world twist.",
            "facebook.cta: one natural, relatable, open-ended question that invites readers to share their own experience or opinion in the comments.",
            "facebook.hashtags: 2 to 3 clean, relevant hashtags (no hashtag stuffing).",
            "facebook.image_search_query: 2 to 3 concrete visual nouns for vivid, well-lit, colorful stock photography (e.g. 'bioluminescent jellyfish glowing', 'honeycomb golden bees', 'aurora borealis night sky', 'vintage brass compass'). NEVER use 'dark portrait', 'black and white', 'shadow', 'silhouette', 'moody', or 'person speaking'.",
            "facebook.cover_image_prompt: vivid editorial photograph representing the physical subject with no text or watermarks.",
            "Return valid JSON only with key 'facebook' containing keys: hook, highlight, body, cta, hashtags, image_search_query, cover_image_prompt.",
        ],
        "output_schema": {
            "facebook": {
                "hook": "string",
                "highlight": "string",
                "body": "string",
                "cta": "string",
                "hashtags": ["string"],
                "image_search_query": "string",
                "cover_image_prompt": "string",
            },
        },
    }
    if retry_reason:
        payload["retry_note"] = f"Previous output failed validation: {retry_reason}. Fix this and return valid JSON."
    return json.dumps(payload, ensure_ascii=False)


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, min(float(value), 30.0))
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
            return max(0.0, min((retry_at - datetime.now(retry_at.tzinfo)).total_seconds(), 30.0))
        except (TypeError, ValueError, OverflowError):
            return None


def _gemini_error_message(exc: urllib.error.HTTPError, api_key: str) -> str:
    """Extract only Google's short error message; never print headers or credentials."""
    try:
        payload = json.loads(exc.read().decode("utf-8", errors="replace"))
        error = payload.get("error", {}) if isinstance(payload, dict) else {}
        message = error.get("message", "") if isinstance(error, dict) else ""
        status = error.get("status", "") if isinstance(error, dict) else ""
        details = f": {message}" if isinstance(message, str) and message else ""
        if isinstance(status, str) and status:
            details += f" ({status})"
    except (json.JSONDecodeError, UnicodeError, OSError):
        details = ""
    if api_key:
        details = details.replace(api_key, "[REDACTED]")
    return details[:600]


def _decode_json_object(raw: str) -> dict[str, Any]:
    """Parse JSON, tolerating Markdown fences or short prose wrappers."""
    fence = chr(96) * 3
    cleaned = raw.strip().lstrip("\ufeff")
    cleaned = re.sub(r"^\s*" + re.escape(fence) + r"(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*" + re.escape(fence) + r"\s*$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    for start, char in enumerate(cleaned):
        if char != "{":
            continue
        depth, in_string, escaped = 0, False, False
        for end in range(start, len(cleaned)):
            current = cleaned[end]
            if in_string:
                if escaped:
                    escaped = False
                elif current == "\\":
                    escaped = True
                elif current == '"':
                    in_string = False
                continue
            if current == '"':
                in_string = True
            elif current == "{":
                depth += 1
            elif current == "}":
                depth -= 1
                if depth == 0:
                    try:
                        parsed = json.loads(cleaned[start:end + 1])
                    except json.JSONDecodeError:
                        break
                    if isinstance(parsed, dict):
                        return parsed
                    break
    raise ValueError("Gemini response did not contain a parseable JSON object.")


def _extract_grounding_urls(candidate: dict[str, Any]) -> list[str]:
    """Extract verified https URLs from Gemini Google Search grounding metadata."""
    metadata = candidate.get("groundingMetadata")
    if not isinstance(metadata, dict):
        return []
    chunks = metadata.get("groundingChunks")
    if not isinstance(chunks, list):
        return []
    urls: list[str] = []
    seen: set[str] = set()
    for chunk in chunks:
        if not isinstance(chunk, dict):
            continue
        web = chunk.get("web")
        if not isinstance(web, dict):
            continue
        uri = web.get("uri")
        if isinstance(uri, str) and uri.startswith("https://") and uri not in seen:
            seen.add(uri)
            urls.append(uri)
    return urls


def parse_gemini_response(result: dict[str, Any]) -> dict[str, Any]:
    """Parse only visible response text, excluding Gemini thought parts."""
    candidates = result.get("candidates") if isinstance(result, dict) else None
    if not isinstance(candidates, list) or not candidates:
        feedback = result.get("promptFeedback", {}) if isinstance(result, dict) else {}
        block_reason = feedback.get("blockReason", "unknown") if isinstance(feedback, dict) else "unknown"
        raise ValueError(f"Gemini returned no candidate (blockReason={block_reason}).")

    candidate = candidates[0] if isinstance(candidates[0], dict) else {}
    finish_reason = candidate.get("finishReason", "unknown")
    content = candidate.get("content", {})
    parts = content.get("parts", []) if isinstance(content, dict) else []
    visible_text = [
        part.get("text", "")
        for part in parts
        if isinstance(part, dict)
        and isinstance(part.get("text"), str)
        and not part.get("thought", False)
    ]
    raw = "".join(visible_text).strip()
    if not raw:
        raise ValueError(
            f"Gemini returned no visible text (finishReason={finish_reason}, parts={len(parts)})."
        )
    try:
        parsed = _decode_json_object(raw)
    except ValueError as exc:
        truncation_hint = (
            "; the response may have been cut off by maxOutputTokens"
            if finish_reason == "MAX_TOKENS"
            else ""
        )
        raise ValueError(
            "Gemini response was not valid JSON "
            f"(finishReason={finish_reason}, visible_text_parts={len(visible_text)}, "
            f"text_chars={len(raw)}{truncation_hint})."
        ) from exc

    grounding_urls = _extract_grounding_urls(candidate)
    if grounding_urls and "source_urls" in parsed and isinstance(parsed["source_urls"], list):
        if not parsed["source_urls"]:
            parsed["source_urls"] = grounding_urls[:3]
    return parsed


def _post_gemini_once(
    api_key: str,
    model: str,
    prompt_text: str,
    *,
    use_search_grounding: bool = False,
    max_attempts: int = 3,
) -> dict[str, Any]:
    endpoint = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        + urllib.parse.quote(model, safe="")
        + ":generateContent"
    )
    gen_config: dict[str, Any] = {"temperature": 0.78, "maxOutputTokens": 5000}
    body: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt_text}]}],
        "generationConfig": gen_config,
    }
    if use_search_grounding:
        body["tools"] = [{"google_search": {}}]
    else:
        gen_config["responseMimeType"] = "application/json"

    request = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )

    retryable_statuses = {429, 500, 502, 503, 504}
    result = None
    for attempt in range(1, max_attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                result = json.loads(response.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            detail = _gemini_error_message(exc, api_key)
            if exc.code not in retryable_statuses or attempt == max_attempts:
                raise RuntimeError(
                    f"Gemini API returned HTTP {exc.code}{detail}. "
                    f"{'Retries exhausted.' if exc.code in retryable_statuses else 'Request was not retried.'}"
                ) from exc
            delay = _retry_after_seconds(exc.headers.get("Retry-After")) or float(2 ** attempt)
            print(f"Gemini returned HTTP {exc.code}; retrying attempt {attempt + 1}/{max_attempts} in {delay:g}s.")
            time.sleep(delay)
        except (TimeoutError, urllib.error.URLError) as exc:
            if attempt == max_attempts:
                raise RuntimeError(
                    f"Gemini network request failed after {max_attempts} attempts: {type(exc).__name__}."
                ) from exc
            delay = float(2 ** attempt)
            print(
                f"Gemini network error ({type(exc).__name__}); "
                f"retrying attempt {attempt + 1}/{max_attempts} in {delay:g}s."
            )
            time.sleep(delay)

    if result is None:
        raise RuntimeError("Gemini request ended without a response.")
    return parse_gemini_response(result)


def discover_gemini_flash_models(api_key: str, *, timeout: int = 20) -> list[str]:
    """Query Gemini /v1beta/models to discover currently available Flash models."""
    excluded_tokens = ("embedding", "tts", "image", "audio", "live")
    request = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models",
        headers={"x-goog-api-key": api_key, "User-Agent": PHOTO_USER_AGENT},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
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
        is_non_lite = 1 if ("lite" not in lower and "exp" not in lower) else 0
        candidates.append((ver_tuple, is_non_lite, short_name))

    candidates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return [item[2] for item in candidates[:4]]


def _post_gemini(
    api_key: str,
    model: str,
    prompt_text: str,
    *,
    use_search_grounding: bool = False,
) -> dict[str, Any]:
    models = configured_gemini_models(model)
    last_error: Exception | None = None
    tried: set[str] = set()
    saw_404 = False

    def _attempt(candidate_model: str) -> dict[str, Any] | None:
        nonlocal last_error, saw_404
        tried.add(candidate_model)
        if use_search_grounding:
            try:
                return _post_gemini_once(
                    api_key,
                    candidate_model,
                    prompt_text,
                    use_search_grounding=True,
                    max_attempts=1,
                )
            except (RuntimeError, ValueError) as exc:
                if "HTTP 404" in str(exc):
                    saw_404 = True
                print(
                    f"Google Search grounding unavailable for {candidate_model} ({exc}); "
                    "falling back to standard JSON mode."
                )
        try:
            return _post_gemini_once(
                api_key, candidate_model, prompt_text, use_search_grounding=False
            )
        except RuntimeError as exc:
            last_error = exc
            if "HTTP 404" in str(exc):
                saw_404 = True
            print(f"Gemini model {candidate_model} failed ({exc}); trying fallback if configured.")
            return None

    for candidate_model in models:
        parsed = _attempt(candidate_model)
        if parsed is not None:
            return parsed

    if saw_404:
        for discovered in discover_gemini_flash_models(api_key):
            if discovered not in tried:
                parsed = _attempt(discovered)
                if parsed is not None:
                    return parsed

    assert last_error is not None
    raise last_error


def request_gemini(
    api_key: str,
    model: str,
    topic: dict[str, Any],
    *,
    max_attempts: int = 3,
) -> dict[str, Any]:
    last_error: Exception | None = None
    retry_reason: str | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            raw = _post_gemini(api_key, model, build_prompt(topic, retry_reason=retry_reason))
            return validate_content(raw)
        except ValueError as exc:
            last_error = exc
            retry_reason = str(exc)
            if attempt < max_attempts:
                print(f"Generated content failed validation (attempt {attempt}/{max_attempts}): {exc}; retrying.")
                continue
            raise
    assert last_error is not None
    raise last_error


def clean_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Generated field '{field}' must be a non-empty string.")
    return value.strip()


def normalize_hashtags(value: Any) -> list[str]:
    if not isinstance(value, list):
        raise ValueError("Hashtags must be a list.")
    tags = []
    for item in value[:5]:
        if isinstance(item, str) and item.strip():
            tag = re.sub(r"[^A-Za-z0-9_]", "", item.strip().lstrip("#"))
            if tag:
                tags.append("#" + tag)
    return tags


def validate_content(content: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(content, dict):
        raise ValueError("Generated content must be a JSON object.")
    facebook = content.get("facebook")
    if not isinstance(facebook, dict):
        raise ValueError("Generated content must include a 'facebook' object.")

    normalized_fb: dict[str, Any] = {
        "hook": clean_text(facebook.get("hook"), "facebook.hook"),
        "body": clean_text(facebook.get("body"), "facebook.body"),
        "cta": clean_text(facebook.get("cta"), "facebook.cta"),
        "hashtags": normalize_hashtags(facebook.get("hashtags"))[:3],
    }
    fb_highlight = facebook.get("highlight")
    if isinstance(fb_highlight, str) and fb_highlight.strip():
        normalized_fb["highlight"] = fb_highlight.strip()
    for optional_key in ("cover_image_prompt", "image_search_query"):
        val = facebook.get(optional_key)
        if isinstance(val, str) and val.strip():
            normalized_fb[optional_key] = val.strip()

    combined_copy = " ".join([
        normalized_fb["hook"],
        normalized_fb["body"],
        normalized_fb["cta"],
    ]).casefold()
    for phrase in BANNED_SLOP_PHRASES:
        if re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", combined_copy):
            raise ValueError(
                f"Generated copy contains banned AI-slop phrase '{phrase}'. Rewrite naturally with concrete specifics."
            )
    for bait in BANNED_ENGAGEMENT_BAIT:
        if re.search(rf"(?<![a-z0-9]){re.escape(bait)}(?![a-z0-9])", combined_copy):
            raise ValueError(
                f"Generated copy contains engagement-bait phrase '{bait}' which Facebook demotes. Ask a genuine open-ended question instead."
            )
    if re.search(r"https?://|\bwww\.", combined_copy):
        raise ValueError(
            "Generated Facebook caption contains an outbound URL which reduces organic reach. Remove links from hook, body, and cta."
        )

    return {"facebook": normalized_fb}


def _load_image_from_bytes(
    data: bytes,
    *,
    min_width: int = 500,
    min_height: int = 350,
) -> Image.Image | None:
    if not data or len(data) > MAX_IMAGE_BYTES:
        return None
    try:
        with Image.open(io.BytesIO(data)) as loaded:
            img = loaded.convert("RGB")
            if img.width < min_width or img.height < min_height:
                return None
            return img
    except Exception:
        return None


def _download_photo_url(
    url: str,
    timeout: int = 15,
    *,
    min_width: int = 500,
    min_height: int = 350,
) -> Image.Image | None:
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": PHOTO_USER_AGENT, "Accept": "image/*,*/*"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if ctype and not ("image/" in ctype or "octet-stream" in ctype):
                return None
            if "svg" in ctype:
                return None
            data = resp.read(MAX_IMAGE_BYTES + 1)
        return _load_image_from_bytes(data, min_width=min_width, min_height=min_height)
    except Exception:
        return None


_PHOTO_NOISE_TERMS = (
    "cgiar",
    "science week",
    "conference",
    "summit",
    "forum",
    "symposium",
    "panel",
    "webinar",
    "podium",
    "banner",
    "press conference",
    "ceremony",
    "award",
    "delegation",
    "ministry",
    "parliament",
    "senate",
    "congress",
    "embassy",
    "united nations",
    "usaid",
    "world bank",
    "unesco",
    "keynote",
    "lecture",
    "speech",
    "train",
    "railway",
    "locomotive",
    "diagram",
    "chart",
    "graph",
    "screenshot",
    "infographic",
    "poster",
    "flyer",
    "presentation",
    "slide",
)

_GENERIC_PHOTO_TOKENS = frozenset({
    "person",
    "people",
    "man",
    "woman",
    "speaking",
    "talking",
    "modern",
    "dark",
    "dramatic",
    "close",
    "view",
    "photo",
    "image",
    "background",
    "style",
    "high",
    "tech",
    "digital",
})


def _is_relevant_photo_meta(meta: str, query: str) -> tuple[bool, int]:
    """Strict relevance and anti-conference/banner filter for candidate photo metadata."""
    clean_meta = " ".join(str(meta or "").lower().split())
    if not clean_meta:
        return False, 0

    raw_query_lower = str(query or "").lower()
    for bad in _PHOTO_NOISE_TERMS:
        if bad in clean_meta and bad not in raw_query_lower:
            return False, 0

    all_tokens = [w.lower() for w in re.findall(r"[A-Za-z0-9]+", query or "") if len(w) > 2]
    specific_tokens = [tok for tok in all_tokens if tok not in _GENERIC_PHOTO_TOKENS]
    tokens = list(dict.fromkeys(specific_tokens or all_tokens))
    if not tokens:
        return False, 0

    matches = sum(
        1
        for tok in tokens
        if re.search(rf"(?<![a-z0-9]){re.escape(tok.rstrip('s'))}[a-z0-9]{{0,3}}(?![a-z0-9])", clean_meta)
    )
    required = 2 if len(tokens) >= 2 else 1
    if matches < required:
        return False, 0
    return True, matches


def _clean_photo_query(query: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", query or "")
    stop = {"the", "and", "for", "with", "that", "this", "from", "about", "into", "your", "how", "why", "once"}
    filtered = [w for w in words if len(w) > 2 and w.lower() not in stop]
    return " ".join((filtered or words)[:4])


def _is_usable_editorial_photo(img: Image.Image) -> bool:
    """Reject pitch-black void photos and gloomy low-key monochrome portraits."""
    sample = img.convert("RGB").resize((64, 64))
    pixels = list(sample.getdata())
    if not pixels:
        return False
    top_pixels = pixels[: int(len(pixels) * 0.6)]
    top_luma = sum(0.299 * r + 0.587 * g + 0.114 * b for r, g, b in top_pixels) / len(top_pixels)
    if top_luma < 32.0:
        return False
    all_luma = sum(0.299 * r + 0.587 * g + 0.114 * b for r, g, b in pixels) / len(pixels)
    mean_spread = sum(max(r, g, b) - min(r, g, b) for r, g, b in pixels) / len(pixels)
    if mean_spread < 7.5 and all_luma < 88.0:
        return False
    return True


def fetch_unsplash_image(query: str) -> Image.Image | None:
    """Fetch a studio-grade portrait photograph from Unsplash when UNSPLASH_ACCESS_KEY is configured."""
    api_key = os.getenv("UNSPLASH_ACCESS_KEY", "").strip()
    if not api_key or not query:
        return None
    params = urllib.parse.urlencode({
        "query": query,
        "per_page": 8,
        "orientation": "portrait",
        "content_filter": "high",
    })
    url = f"https://api.unsplash.com/search/photos?{params}"
    try:
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Client-ID {api_key}",
                "Accept-Version": "v1",
                "User-Agent": PHOTO_USER_AGENT,
            },
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        scored: list[tuple[int, str]] = []
        for photo in payload.get("results") or []:
            if not isinstance(photo, dict):
                continue
            urls = photo.get("urls")
            src = (urls or {}).get("regular") or (urls or {}).get("full")
            if not isinstance(src, str):
                continue
            meta = " ".join([
                str(photo.get("alt_description") or ""),
                str(photo.get("description") or ""),
            ])
            ok, score = _is_relevant_photo_meta(meta, query)
            if ok:
                scored.append((score, src))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        for _score, src in scored[:6]:
            img = _download_photo_url(src)
            if img is not None and _is_usable_editorial_photo(img):
                print(f"Fetched real background photo from Unsplash for query: {query!r}")
                return img
    except Exception as exc:
        print(f"Unsplash photo search skipped ({type(exc).__name__}).")
    return None


def fetch_pixabay_image(query: str) -> Image.Image | None:
    """Fetch a high-resolution photograph from Pixabay when PIXABAY_API_KEY is configured."""
    api_key = os.getenv("PIXABAY_API_KEY", "").strip()
    if not api_key or not query:
        return None
    params = urllib.parse.urlencode({
        "key": api_key,
        "q": query,
        "image_type": "photo",
        "safesearch": "true",
        "per_page": 8,
    })
    url = f"https://pixabay.com/api/?{params}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": PHOTO_USER_AGENT})
        with urllib.request.urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        scored: list[tuple[int, str]] = []
        for hit in payload.get("hits") or []:
            if not isinstance(hit, dict):
                continue
            w = int(hit.get("imageWidth") or hit.get("webformatWidth") or 0)
            h = int(hit.get("imageHeight") or hit.get("webformatHeight") or 0)
            if (w and w < 650) or (h and h < 450):
                continue
            src = hit.get("largeImageURL") or hit.get("webformatURL")
            if not isinstance(src, str):
                continue
            ok, score = _is_relevant_photo_meta(str(hit.get("tags") or ""), query)
            if ok:
                scored.append((score, src))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        for _score, src in scored[:6]:
            img = _download_photo_url(src)
            if img is not None and _is_usable_editorial_photo(img):
                print(f"Fetched real background photo from Pixabay for query: {query!r}")
                return img
    except Exception as exc:
        print(f"Pixabay photo search skipped ({type(exc).__name__}).")
    return None


def fetch_pexels_image(query: str) -> Image.Image | None:
    api_key = os.getenv("PEXELS_API_KEY", "").strip()
    if not api_key or not query:
        return None
    url = (
        "https://api.pexels.com/v1/search?per_page=8&orientation=portrait&query="
        + urllib.parse.quote(query)
    )
    try:
        req = urllib.request.Request(
            url, headers={"Authorization": api_key, "User-Agent": PHOTO_USER_AGENT}
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        scored: list[tuple[int, str]] = []
        for photo in payload.get("photos") or []:
            if not isinstance(photo, dict):
                continue
            src = (photo.get("src") or {}).get("large2x") or (photo.get("src") or {}).get("large")
            if not isinstance(src, str):
                continue
            ok, score = _is_relevant_photo_meta(str(photo.get("alt") or ""), query)
            if ok:
                scored.append((score, src))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        for _score, src in scored[:6]:
            img = _download_photo_url(src)
            if img is not None and _is_usable_editorial_photo(img):
                print(f"Fetched real background photo from Pexels for query: {query!r}")
                return img
    except Exception as exc:
        print(f"Pexels photo search skipped ({type(exc).__name__}).")
    return None


def fetch_wikipedia_image(query: str) -> Image.Image | None:
    """Fetch the iconic lead real photograph from Wikipedia articles matching the topic."""
    if not query:
        return None
    params = urllib.parse.urlencode({
        "action": "query",
        "generator": "search",
        "gsrsearch": query,
        "gsrlimit": "6",
        "prop": "pageimages",
        "piprop": "thumbnail",
        "pithumbsize": "1280",
        "format": "json",
    })
    url = f"https://en.wikipedia.org/w/api.php?{params}"
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": PHOTO_USER_AGENT, "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        pages = list(((payload.get("query") or {}).get("pages") or {}).values())
        pages.sort(key=lambda item: int(item.get("index", 999)))
        query_tokens = {
            w.lower() for w in re.findall(r"[A-Za-z0-9]+", query)
            if len(w) > 2
            and w.lower() not in {
                "the", "and", "for", "two", "cute", "funny", "weird", "huge",
                "giant", "real", "boring", "crazy", "wild", "secret", "hidden",
                "best", "free", "new", "top", "turn", "any", "into", "using",
            }
        }
        for page in pages:
            page_title = str(page.get("title") or "").lower()
            if query_tokens and not any(tok in page_title or tok.rstrip("s") in page_title for tok in query_tokens):
                continue
            thumb = page.get("thumbnail")
            if not isinstance(thumb, dict):
                continue
            img_url = thumb.get("source")
            if not isinstance(img_url, str) or not img_url.startswith("https://"):
                continue
            lower_url = img_url.lower()
            # Skip maps, flags, logos, diagrams, and SVGs; keep real photos.
            if any(
                bad in lower_url
                for bad in (".svg", "flag_of_", "map_", "_map.", "logo", "coat_of_arms", "diagram", "chart", "deceased")
            ):
                continue
            w = int(thumb.get("width") or 0)
            h = int(thumb.get("height") or 0)
            if w < 600 or h < 420:
                continue
            ratio = w / float(h)
            if not (0.45 <= ratio <= 2.2):
                continue
            img = _download_photo_url(img_url)
            if img is not None:
                print(f"Fetched real background photo from Wikipedia ({page.get('title', '')}) for query: {query!r}")
                return img
    except Exception as exc:
        print(f"Wikipedia photo search skipped for {query!r} ({type(exc).__name__}).")
    return None


def fetch_openverse_image(query: str) -> Image.Image | None:
    """Fetch a relevant, watermark-free high-res photograph from Openverse (no API key needed)."""
    if not query:
        return None
    params = urllib.parse.urlencode({
        "q": query,
        "category": "photograph",
        "page_size": 15,
    })
    url = f"https://api.openverse.org/v1/images/?{params}"
    query_tokens = {w.lower() for w in re.findall(r"[A-Za-z0-9]+", query) if len(w) > 2}
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": PHOTO_USER_AGENT, "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        results = payload.get("results") or []
        scored: list[tuple[int, str]] = []
        for item in results:
            if not isinstance(item, dict):
                continue
            img_url = item.get("url")
            if not isinstance(img_url, str) or not img_url.startswith("https://"):
                continue
            lower_url = img_url.lower()
            if any(ext in lower_url for ext in (".svg", ".gif", ".tif", ".tiff")):
                continue
            w = int(item.get("width") or 0)
            h = int(item.get("height") or 0)
            if w < 650 or h < 450:
                continue
            ratio = w / float(h)
            if not (0.45 <= ratio <= 2.3):
                continue
            title_text = str(item.get("title") or "").lower()
            tag_text = " ".join(
                str(t.get("name", "")).lower() for t in (item.get("tags") or []) if isinstance(t, dict)
            )
            meta = f"{title_text} {tag_text}"
            ok, matches = _is_relevant_photo_meta(meta, query)
            if not ok:
                continue
            scored.append((matches, img_url))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        for _score, img_url in scored[:6]:
            img = _download_photo_url(img_url)
            if img is not None and _is_usable_editorial_photo(img):
                print(f"Fetched real background photo from Openverse for query: {query!r}")
                return img
    except Exception as exc:
        print(f"Openverse photo search skipped for {query!r} ({type(exc).__name__}).")
    return None


def fetch_wikimedia_image(query: str, *, require_all_tokens: bool = False) -> Image.Image | None:
    """Fetch a real editorial photograph from Wikimedia Commons (no API key needed)."""
    if not query:
        return None
    params = urllib.parse.urlencode({
        "action": "query",
        "generator": "search",
        "gsrnamespace": "6",
        "gsrsearch": f"filetype:bitmap {query}",
        "gsrlimit": "10",
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": "1280",
        "format": "json",
    })
    url = f"https://commons.wikimedia.org/w/api.php?{params}"
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": PHOTO_USER_AGENT, "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        pages = (payload.get("query") or {}).get("pages") or {}
        scored: list[tuple[int, str]] = []
        name_tokens = [w.lower() for w in re.findall(r"[A-Za-z0-9]+", query) if len(w) >= 3]
        for page in pages.values():
            infos = page.get("imageinfo") or []
            if not infos or not isinstance(infos[0], dict):
                continue
            info = infos[0]
            mime = (info.get("mime") or "").lower()
            if mime not in {"image/jpeg", "image/png", "image/webp"}:
                continue
            w = int(info.get("width") or 0)
            h = int(info.get("height") or 0)
            if w < 500 or h < 420:
                continue
            ratio = w / float(h)
            if not (0.45 <= ratio <= 2.3):
                continue
            ext = info.get("extmetadata") if isinstance(info.get("extmetadata"), dict) else {}
            title_meta = str(page.get("title") or "")
            desc_meta = str((ext.get("ImageDescription") or {}).get("value") or "")
            obj_meta = str((ext.get("ObjectName") or {}).get("value") or "")
            combined_meta = f"{title_meta} {obj_meta} {desc_meta}"

            if require_all_tokens:
                low_title = title_meta.lower()
                if not name_tokens or not all(tok in low_title for tok in name_tokens):
                    continue
                score = len(name_tokens)
            else:
                ok, score = _is_relevant_photo_meta(combined_meta, query)
                if not ok:
                    continue

            candidate_url = info.get("thumburl") or info.get("url")
            if isinstance(candidate_url, str) and candidate_url.startswith("https://"):
                scored.append((score, candidate_url))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        for _score, img_url in scored[:6]:
            img = _download_photo_url(img_url)
            if img is not None:
                print(f"Fetched real background photo from Wikimedia Commons for query: {query!r}")
                return img
    except Exception as exc:
        print(f"Wikimedia photo search skipped for {query!r} ({type(exc).__name__}).")
    return None


def generate_cover_image_gemini(api_key: str, prompt: str) -> Image.Image | None:
    """Optional Gemini native image generation / Imagen when quota is available."""
    if not api_key or not prompt:
        return None
    configured = os.getenv("GEMINI_IMAGE_MODEL", "").strip()
    if not configured:
        return None

    full_prompt = (
        f"{prompt.strip()}. High-contrast editorial photojournalism style, dramatic lighting, "
        "clean focal subject, strictly no text, no words, no logos, no watermarks."
    )
    try:
        if configured.startswith("imagen-"):
            endpoint = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                + urllib.parse.quote(configured, safe="")
                + ":predict"
            )
            body = {
                "instances": [{"prompt": full_prompt}],
                "parameters": {"sampleCount": 1, "aspectRatio": "3:4"},
            }
        else:
            endpoint = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                + urllib.parse.quote(configured, safe="")
                + ":generateContent"
            )
            body = {
                "contents": [{"role": "user", "parts": [{"text": full_prompt}]}],
                "generationConfig": {"responseModalities": ["IMAGE"]},
            }

        req = urllib.request.Request(
            endpoint,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8"))

        if configured.startswith("imagen-"):
            preds = payload.get("predictions") or []
            b64 = preds[0].get("bytesBase64Encoded") if preds and isinstance(preds[0], dict) else None
            if isinstance(b64, str) and b64:
                img = _load_image_from_bytes(base64.b64decode(b64))
                if img is not None:
                    print(f"Generated cover image via {configured}.")
                    return img
        else:
            for cand in payload.get("candidates") or []:
                for part in (cand.get("content") or {}).get("parts") or []:
                    inline = part.get("inlineData") or part.get("inline_data")
                    if isinstance(inline, dict) and isinstance(inline.get("data"), str):
                        img = _load_image_from_bytes(base64.b64decode(inline["data"]))
                        if img is not None:
                            print(f"Generated cover image via {configured}.")
                            return img
    except urllib.error.HTTPError as exc:
        detail = _gemini_error_message(exc, api_key)
        print(f"Gemini cover image skipped for {configured}: HTTP {exc.code}{detail}")
    except Exception as exc:
        print(f"Gemini cover image skipped for {configured}: {type(exc).__name__}")
    return None


def _match_brand_entry(text: str) -> dict[str, Any] | None:
    lowered = (text or "").casefold()
    if not lowered.strip():
        return None
    for entry in BRAND_VISUAL_REGISTRY:
        for kw in entry["keywords"]:
            if re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", lowered):
                return entry
    return None


def resolve_brand_visual_context(topic: dict, headline: str = "") -> dict[str, Any]:
    """Resolve featured person portrait name, brand logo file/domain, and circular badge background."""
    explicit_brand = str(topic.get("brand_name") or "").strip() if isinstance(topic, dict) else ""
    explicit_person = str(topic.get("featured_person") or "").strip() if isinstance(topic, dict) else ""
    explicit_domain = str(topic.get("brand_domain") or "").strip().lower() if isinstance(topic, dict) else ""
    title = str(topic.get("title") or "").strip() if isinstance(topic, dict) else ""

    matched = _match_brand_entry(explicit_brand) or _match_brand_entry(f"{title} {headline}")
    if matched:
        return {
            "brand_name": explicit_brand or matched["brand_name"],
            "person": explicit_person or matched["person"],
            "wikimedia_logo": matched["wikimedia_logo"],
            "domain": explicit_domain or matched["domain"],
            "badge_bg": matched["badge_bg"],
        }
    return {
        "brand_name": explicit_brand,
        "person": explicit_person,
        "wikimedia_logo": "",
        "domain": explicit_domain,
        "badge_bg": (255, 255, 255),
    }


def _download_logo_rgba(url: str, timeout: int = 12) -> Image.Image | None:
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": PHOTO_USER_AGENT, "Accept": "image/png,image/webp,image/*,*/*"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if ctype and not ("image/" in ctype or "octet-stream" in ctype):
                return None
            if "svg" in ctype:
                return None
            data = resp.read(MAX_IMAGE_BYTES + 1)
        if not data or len(data) > MAX_IMAGE_BYTES:
            return None
        with Image.open(io.BytesIO(data)) as loaded:
            rgba = loaded.convert("RGBA")
            if rgba.width < 48 or rgba.height < 48:
                return None
            return rgba
    except Exception:
        return None


def fetch_person_portrait(person_name: str) -> Image.Image | None:
    """Fetch a high-resolution real portrait of the featured person from Wikipedia / Wikimedia Commons."""
    clean_name = (person_name or "").strip()
    if not clean_name:
        return None
    try:
        params = urllib.parse.urlencode({
            "action": "query",
            "titles": clean_name,
            "redirects": "1",
            "prop": "pageimages",
            "piprop": "original|thumbnail",
            "pithumbsize": "1280",
            "format": "json",
        })
        req = urllib.request.Request(
            f"https://en.wikipedia.org/w/api.php?{params}",
            headers={"User-Agent": PHOTO_USER_AGENT, "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        pages = list(((payload.get("query") or {}).get("pages") or {}).values())
        for page in pages:
            if not isinstance(page, dict):
                continue
            for key in ("original", "thumbnail"):
                meta_img = page.get(key)
                if not isinstance(meta_img, dict):
                    continue
                img_url = meta_img.get("source")
                w = int(meta_img.get("width") or 0)
                h = int(meta_img.get("height") or 0)
                if (
                    isinstance(img_url, str)
                    and img_url.startswith("https://")
                    and w >= 360
                    and h >= 420
                    and not any(bad in img_url.lower() for bad in (".svg", "logo", "flag_of_", "map_"))
                ):
                    img = _download_photo_url(img_url, min_width=360, min_height=420)
                    if img is not None:
                        print(f"Fetched real portrait from Wikipedia ({key}) for {clean_name!r}")
                        return img
    except Exception as exc:
        print(f"Wikipedia portrait lookup skipped for {clean_name!r} ({type(exc).__name__}).")

    # Fallback: Wikimedia Commons bitmap search strictly matching the person's full name in title
    img = fetch_wikimedia_image(clean_name, require_all_tokens=True)
    if img is not None:
        print(f"Fetched real portrait from Wikimedia Commons for {clean_name!r}")
    return img


def fetch_brand_logo(brand_ctx: dict[str, Any]) -> Image.Image | None:
    """Fetch a crisp RGBA brand icon/logo from Wikimedia Commons (SVG->PNG) or Google s2 favicon."""
    wiki_file = str(brand_ctx.get("wikimedia_logo") or "").strip()
    domain = str(brand_ctx.get("domain") or "").strip()
    label = str(brand_ctx.get("brand_name") or domain or "brand")

    if wiki_file:
        try:
            params = urllib.parse.urlencode({
                "action": "query",
                "titles": wiki_file,
                "redirects": "1",
                "prop": "imageinfo",
                "iiprop": "url|mime",
                "iiurlwidth": "512",
                "format": "json",
            })
            req = urllib.request.Request(
                f"https://commons.wikimedia.org/w/api.php?{params}",
                headers={"User-Agent": PHOTO_USER_AGENT, "Accept": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            pages = list(((payload.get("query") or {}).get("pages") or {}).values())
            for page in pages:
                infos = page.get("imageinfo") if isinstance(page, dict) else None
                if not infos or not isinstance(infos[0], dict):
                    continue
                thumb_url = infos[0].get("thumburl") or infos[0].get("url")
                logo = _download_logo_rgba(str(thumb_url or ""))
                if logo is not None:
                    print(f"Fetched brand logo from Wikimedia Commons for {label!r}")
                    return logo
        except Exception as exc:
            print(f"Wikimedia brand logo lookup skipped for {label!r} ({type(exc).__name__}).")

    if domain:
        logo = _download_logo_rgba(f"https://www.google.com/s2/favicons?domain={urllib.parse.quote(domain)}&sz=256")
        if logo is not None:
            print(f"Fetched brand logo via domain icon for {domain!r}")
            return logo
    return None


def fetch_cover_image(
    topic: dict,
    image_prompt: str = "",
    api_key: str = "",
    search_query: str = "",
    person_name: str = "",
) -> Image.Image | None:
    """Fetch a real high-resolution photograph matching the person or story."""
    resolved_person = (person_name or "").strip() or resolve_brand_visual_context(topic).get("person", "")
    if resolved_person:
        portrait = fetch_person_portrait(resolved_person)
        if portrait is not None:
            return portrait

    queries: list[str] = []
    for raw in (
        search_query,
        topic.get("image_search_query", "") if isinstance(topic, dict) else "",
    ):
        cleaned = _clean_photo_query(str(raw or ""))
        if cleaned and cleaned not in queries:
            queries.append(cleaned)
        words = cleaned.split()
        if len(words) >= 3:
            core = " ".join(words[:2])
            if core and core not in queries:
                queries.append(core)

    if not queries:
        return None

    # 1-5: Try dedicated real-photo engines using topic-specific image_search_query only
    for fetcher in (
        fetch_unsplash_image,
        fetch_pixabay_image,
        fetch_pexels_image,
        fetch_openverse_image,
        fetch_wikimedia_image,
    ):
        for q in queries[:2]:
            img = fetcher(q)
            if img is not None:
                return img

    # 6. Fallback to Wikipedia PageImages on search_query only (never raw topic title sentences)
    for q in queries[:2]:
        img = fetch_wikipedia_image(q)
        if img is not None:
            return img

    # 7. Optional Gemini image model if explicitly configured
    if api_key and image_prompt:
        img = generate_cover_image_gemini(api_key, image_prompt)
        if img is not None:
            return img

    # 8. Category-matched visual fallback query across stock/Openverse sources
    fallback_queries = [pillar_fallback, "neon studio lighting", "dramatic night city"]
    for fq in fallback_queries:
        for fetcher in (fetch_unsplash_image, fetch_pixabay_image, fetch_pexels_image, fetch_openverse_image):
            img = fetcher(fq)
            if img is not None:
                return img

    print("Cover photo unavailable; falling back to dark editorial backdrop.")
    return None


def font(size: int, bold: bool = False, condensed: bool = False):
    if condensed and bold:
        candidates = [
            "/usr/share/fonts/truetype/liberation2/LiberationSansNarrow-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
            "C:/Windows/Fonts/impact.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/segoeuib.ttf",
        ]
    elif bold:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/segoeuib.ttf",
        ]
    else:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
        ]
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size)
    try:
        font_name = "arialbd.ttf" if bold else "arial.ttf"
        return ImageFont.truetype(font_name, size=size)
    except OSError:
        pass
    return ImageFont.load_default()


def _clean_display_headline(headline: str) -> str:
    text = headline.strip()
    if text.endswith(".") and not text.endswith("..."):
        text = text[:-1].rstrip()
    return text


def find_highlight_span(words: list[str], highlight: str | None) -> tuple[int, int] | None:
    """Return inclusive (start, end) word indices to color in the theme accent."""
    if not words:
        return None
    norm = [re.sub(r"[^A-Z0-9]", "", w.upper()) for w in words]
    if isinstance(highlight, str) and highlight.strip():
        h_words = [re.sub(r"[^A-Z0-9]", "", w.upper()) for w in highlight.split()]
        h_words = [w for w in h_words if w]
        if h_words and len(h_words) <= len(norm):
            for i in range(len(norm) - len(h_words) + 1):
                if norm[i:i + len(h_words)] == h_words:
                    return (i, i + len(h_words) - 1)
    if len(words) >= 4:
        span_len = 3 if len(words) >= 7 else 2
        start = max(1, (len(words) - span_len) // 2)
        return (start, min(len(words) - 1, start + span_len - 1))
    if len(words) >= 2:
        return (len(words) - 1, len(words) - 1)
    return None


def draw_highlighted_headline(
    draw: ImageDraw.ImageDraw,
    headline: str,
    highlight: str | None,
    *,
    y_start: int,
    max_width: int,
    selected_font,
    normal_fill: str,
    accent_fill: str,
    centered: bool = True,
    x_left: int = 0,
    line_gap: int = 12,
    max_lines: int = 4,
    shadow: bool = True,
) -> int:
    """Render bold ALL-CAPS magazine typography with subtle drop shadow and accent highlight."""
    words = _clean_display_headline(headline).upper().split()
    if not words:
        return y_start
    span = find_highlight_span(words, highlight)

    lines: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    for idx, word in enumerate(words):
        candidate_text = " ".join(w for _, w in current + [(idx, word)])
        if current and draw.textbbox((0, 0), candidate_text, font=selected_font)[2] > max_width:
            lines.append(current)
            current = [(idx, word)]
        else:
            current.append((idx, word))
    if current:
        lines.append(current)

    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last_idx, last_word = lines[-1][-1]
        lines[-1][-1] = (last_idx, last_word.rstrip(".,;:!?"))

    bbox = selected_font.getbbox("AG")
    line_height = (bbox[3] - bbox[1]) + line_gap
    space_w = draw.textbbox((0, 0), " ", font=selected_font)[2]

    y = y_start
    for line in lines:
        full_text = " ".join(w for _, w in line)
        line_w = draw.textbbox((0, 0), full_text, font=selected_font)[2]
        x = (WIDTH - line_w) // 2 if centered else x_left
        for pos, (word_idx, word) in enumerate(line):
            fill = accent_fill if (span and span[0] <= word_idx <= span[1]) else normal_fill
            if shadow:
                draw.text((x + 3, y + 4), word, font=selected_font, fill="#000000")
            draw.text((x, y), word, font=selected_font, fill=fill)
            word_w = draw.textbbox((0, 0), word, font=selected_font)[2]
            x += word_w + (space_w if pos < len(line) - 1 else 0)
        y += line_height
    return y


def _fit_cover_image(
    image: Image.Image,
    target_w: int,
    target_h: int,
    top_bias: float = 0.14,
) -> Image.Image:
    """Center-crop and resize image to fill (target_w, target_h) without distortion or cropping heads."""
    src_w, src_h = image.size
    scale = max(target_w / src_w, target_h / src_h)
    new_w = max(target_w, int(round(src_w * scale)))
    new_h = max(target_h, int(round(src_h * scale)))
    resized = image.resize((new_w, new_h), Image.Resampling.LANCZOS)
    left = (new_w - target_w) // 2
    top = max(0, min(new_h - target_h, int((new_h - target_h) * top_bias)))
    return resized.crop((left, top, left + target_w, top + target_h))


def _paste_brand_logo_medallion(
    canvas: Image.Image,
    logo_img: Image.Image,
    center: tuple[int, int],
    diameter: int = 260,
    badge_bg: tuple[int, int, int] = (255, 255, 255),
) -> None:
    """Composite a crisp circular brand logo medallion with a white ring and soft drop shadow."""
    cx, cy = center
    pad = 44
    box_size = diameter + pad * 2
    shadow_layer = Image.new("RGBA", (box_size, box_size), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow_layer)
    sdraw.ellipse((pad, pad + 10, pad + diameter, pad + diameter + 10), fill=(0, 0, 0, 140))
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=18))

    # Supersampled 2x circle badge for razor-sharp anti-aliased white border
    ss = diameter * 2
    ring_px = 18
    disc_ss = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    ddraw = ImageDraw.Draw(disc_ss)
    ddraw.ellipse((0, 0, ss - 1, ss - 1), fill=(255, 255, 255, 255))
    ddraw.ellipse((ring_px, ring_px, ss - 1 - ring_px, ss - 1 - ring_px), fill=badge_bg + (255,))
    disc = disc_ss.resize((diameter, diameter), Image.Resampling.LANCZOS)

    # Trim transparent margin and fit logo icon neatly inside inner disc
    logo_rgba = logo_img.convert("RGBA")
    bbox = logo_rgba.getbbox()
    if bbox:
        logo_rgba = logo_rgba.crop(bbox)
    max_icon = int(diameter * 0.62)
    scale = min(max_icon / max(1, logo_rgba.width), max_icon / max(1, logo_rgba.height))
    icon_w = max(1, int(round(logo_rgba.width * scale)))
    icon_h = max(1, int(round(logo_rgba.height * scale)))
    resized_logo = logo_rgba.resize((icon_w, icon_h), Image.Resampling.LANCZOS)
    disc.alpha_composite(resized_logo, ((diameter - icon_w) // 2, (diameter - icon_h) // 2))

    base_rgba = canvas.convert("RGBA")
    base_rgba.alpha_composite(shadow_layer, (cx - box_size // 2, cy - box_size // 2))
    base_rgba.alpha_composite(disc, (cx - diameter // 2, cy - diameter // 2))
    canvas.paste(base_rgba.convert("RGB"), (0, 0))


def _draw_editorial_divider(canvas: Image.Image, y: int) -> None:
    """Draw a thin horizontal editorial rule with a small centered geometric emblem."""
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    cx = WIDTH // 2
    gap = 34
    line_rgba = (255, 255, 255, 95)
    odraw.line((68, y, cx - gap, y), fill=line_rgba, width=2)
    odraw.line((cx + gap, y, WIDTH - 68, y), fill=line_rgba, width=2)
    # Minimal centered rosette / compass ornament
    emblem_rgba = (255, 255, 255, 190)
    odraw.ellipse((cx - 12, y - 12, cx + 12, y + 12), outline=emblem_rgba, width=2)
    odraw.polygon([(cx, y - 8), (cx + 8, y), (cx, y + 8), (cx - 8, y)], outline=emblem_rgba)
    odraw.ellipse((cx - 3, y - 3, cx + 3, y + 3), fill=emblem_rgba)
    blended = Image.alpha_composite(canvas.convert("RGBA"), overlay)
    canvas.paste(blended.convert("RGB"), (0, 0))


def _grade_editorial_photo(photo: Image.Image) -> Image.Image:
    """Apply subtle studio magazine color grading (rich contrast + crisp saturation)."""
    graded = ImageEnhance.Contrast(photo).enhance(1.08)
    graded = ImageEnhance.Color(graded).enhance(1.06)
    graded = ImageEnhance.Brightness(graded).enhance(0.98)
    return graded


def _apply_portrait_stage_backdrop(
    canvas: Image.Image,
    portrait_image: Image.Image,
    theme: dict[str, Any],
    *,
    stage_height: int = HEIGHT,
    shift_x: int = 0,
) -> None:
    """Frame a person portrait full-bleed across the entire slide with head-safe crop and bottom scrim."""
    _ = (stage_height, shift_x)
    _apply_fullbleed_photo_backdrop(
        canvas,
        portrait_image,
        theme,
        dark_start_ratio=0.50,
        scrim_solid_ratio=1.0,
        dark_peak_alpha=195,
        top_bias=0.08,
        top_vignette=False,
    )


def _is_howto_content(pillar: str, headline: str) -> bool:
    badge = format_category_badge(pillar, fallback="")
    if badge not in PRACTICAL_PILLARS:
        return False
    lower = (headline or "").casefold()
    return any(
        tok in lower
        for tok in ("how ", "tip", "trick", "hack", "step", "workflow", "setup", "prompt", "shortcut", "hidden", "secret feature", "free tool")
    )


def _apply_fullbleed_photo_backdrop(
    canvas: Image.Image,
    cover_image: Image.Image | None,
    theme: dict[str, Any],
    *,
    dark_start_ratio: float = 0.50,
    scrim_solid_ratio: float = 1.0,
    dark_peak_alpha: int = 195,
    top_bias: float = 0.14,
    top_vignette: bool = False,
) -> None:
    """Render a full-bleed real photograph with studio color grading and subtle lower headline scrim."""
    bg_rgb = theme["bg_rgb"]
    if cover_image is not None:
        fitted = _grade_editorial_photo(
            _fit_cover_image(cover_image, WIDTH, HEIGHT, top_bias=top_bias)
        )
        base = fitted.convert("RGBA")
    else:
        # Clean dark moody fallback when offline (--dry-run)
        base = Image.new("RGBA", (WIDTH, HEIGHT), bg_rgb + (255,))
        glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        gdraw = ImageDraw.Draw(glow)
        gdraw.ellipse((WIDTH // 2 - 420, -100, WIDTH // 2 + 420, 620), fill=theme["accent_rgb"] + (75,))
        gdraw.ellipse((-120, 260, 480, 820), fill=theme["secondary_rgb"] + (55,))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=140))
        base = Image.alpha_composite(base, glow)

    scrim = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(scrim)

    if top_vignette:
        top_vignette_h = 240
        for y in range(top_vignette_h):
            t = 1.0 - (y / float(top_vignette_h))
            alpha = int(175 * (t ** 1.4))
            sdraw.line((0, y, WIDTH, y), fill=bg_rgb + (alpha,))

    scrim_start = int(HEIGHT * dark_start_ratio)
    scrim_solid = max(scrim_start + 1, int(HEIGHT * scrim_solid_ratio))
    for y in range(scrim_start, HEIGHT):
        if y >= scrim_solid:
            alpha = dark_peak_alpha
        else:
            t = (y - scrim_start) / float(scrim_solid - scrim_start)
            alpha = int(dark_peak_alpha * (t ** 1.35))
        sdraw.line((0, y, WIDTH, y), fill=bg_rgb + (alpha,))

    blended = Image.alpha_composite(base, scrim)
    canvas.paste(blended.convert("RGB"), (0, 0))


def _apply_blurred_photo_backdrop(
    canvas: Image.Image,
    cover_image: Image.Image | None,
    theme: dict[str, Any],
) -> None:
    """Use a softly blurred, darkened version of the real photo on Slides 2-4 for magazine cohesion."""
    bg_rgb = theme["bg_rgb"]
    if cover_image is not None:
        fitted = _fit_cover_image(cover_image, WIDTH, HEIGHT)
        blurred = fitted.filter(ImageFilter.GaussianBlur(radius=34)).convert("RGBA")
        tint = Image.new("RGBA", (WIDTH, HEIGHT), bg_rgb + (188,))
        blended = Image.alpha_composite(blurred, tint)
        canvas.paste(blended.convert("RGB"), (0, 0))
    else:
        base = Image.new("RGBA", (WIDTH, HEIGHT), bg_rgb + (255,))
        glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        gdraw = ImageDraw.Draw(glow)
        gdraw.ellipse((WIDTH - 460, -140, WIDTH + 120, 420), fill=theme["accent_rgb"] + (45,))
        gdraw.ellipse((-180, HEIGHT - 420, 360, HEIGHT + 120), fill=theme["secondary_rgb"] + (32,))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=140))
        blended = Image.alpha_composite(base, glow)
        canvas.paste(blended.convert("RGB"), (0, 0))


def _paste_glass_card(
    canvas: Image.Image,
    box: tuple[int, int, int, int],
    *,
    radius: int,
    fill_rgba: tuple[int, int, int, int],
    outline_rgba: tuple[int, int, int, int],
    outline_width: int = 2,
) -> None:
    """Alpha-composite a sleek frosted dark glass card onto the canvas."""
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ldraw = ImageDraw.Draw(layer)
    ldraw.rounded_rectangle(box, radius=radius, fill=fill_rgba, outline=outline_rgba, width=outline_width)
    blended = Image.alpha_composite(canvas.convert("RGBA"), layer)
    canvas.paste(blended.convert("RGB"), (0, 0))


def wrap_by_pixels(draw, value: str, selected_font, max_width: int) -> list[str]:
    words = value.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and draw.textbbox((0, 0), candidate, font=selected_font)[2] > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def wrap_paragraphs(draw, value: str, selected_font, max_width: int) -> list[list[str]]:
    """Wrap text while preserving explicit paragraph breaks (\\n)."""
    raw_paragraphs = [p.strip() for p in re.split(r"\n+", value.strip()) if p.strip()]
    return [wrap_by_pixels(draw, paragraph, selected_font, max_width) for paragraph in raw_paragraphs]


def measure_paragraphs_height(
    paragraphs: list[list[str]],
    selected_font,
    line_gap: int,
    paragraph_gap: int,
) -> int:
    if not paragraphs:
        return 0
    bbox = selected_font.getbbox("Ag")
    glyph_h = bbox[3] - bbox[1]
    line_height = glyph_h + line_gap
    total_lines = sum(len(p) for p in paragraphs)
    if total_lines == 0:
        return 0
    gaps = max(0, len(paragraphs) - 1) * paragraph_gap
    return (total_lines - 1) * line_height + glyph_h + gaps


def draw_wrapped(
    draw,
    value: str,
    xy: tuple[int, int],
    selected_font,
    fill: str,
    max_width: int,
    line_gap: int = 18,
    paragraph_gap: int = 14,
    max_lines: int | None = None,
    end_on_sentence: bool = False,
    max_y: int | None = None,
) -> int:
    x, y = xy
    paragraphs = wrap_paragraphs(draw, value, selected_font, max_width)
    if not paragraphs:
        return y

    bbox = selected_font.getbbox("Ag")
    glyph_h = bbox[3] - bbox[1]
    line_height = glyph_h + line_gap

    items: list[tuple[str, bool]] = []
    for p_idx, p_lines in enumerate(paragraphs):
        for l_idx, line in enumerate(p_lines):
            items.append((line, p_idx > 0 and l_idx == 0))

    if max_lines is not None and len(items) > max_lines:
        trimmed_items = items[:max_lines]
        if end_on_sentence:
            flat_text = " ".join(line for line, _ in trimmed_items).strip()
            match = list(re.finditer(r"[.!?](?:[\"')\]]+)?(?=\s|$)", flat_text))
            if match:
                trimmed = flat_text[:match[-1].end()].strip()
                if trimmed:
                    flat_text = trimmed
            re_lines = wrap_by_pixels(draw, flat_text, selected_font, max_width)[:max_lines]
            items = [(line, False) for line in re_lines] or trimmed_items
        else:
            last_line, last_flag = trimmed_items[-1]
            while last_line and draw.textbbox((0, 0), last_line + "…", font=selected_font)[2] > max_width:
                last_line = last_line[:-1]
            trimmed_items[-1] = (last_line.rstrip() + "…", last_flag)
            items = trimmed_items

    for line, is_para_start in items:
        if is_para_start:
            y += paragraph_gap
        if max_y is not None and y + glyph_h > max_y:
            break
        draw.text((x, y), line, font=selected_font, fill=fill)
        y += line_height
    return y


def format_category_badge(pillar: str, fallback: str = "FUN FACT", max_chars: int = 28) -> str:
    """Format a crisp uppercase badge label without ever truncating mid-word."""
    raw = (pillar or "").strip()
    if not raw:
        return fallback
    mapped = PILLAR_BADGE_LABELS.get(raw.casefold()) or PILLAR_BADGE_LABELS.get(
        raw.split(":", 1)[0].strip().casefold()
    )
    if mapped:
        return mapped
    upper = raw.upper()
    if len(upper) <= max_chars:
        return upper
    words = upper.split()
    kept: list[str] = []
    for word in words:
        candidate = " ".join(kept + [word])
        if len(candidate) > max_chars:
            break
        kept.append(word)
    return " ".join(kept) if kept else upper[:max_chars]


def format_footer_tag(pillar: str, theme: dict[str, Any]) -> str:
    """Return a category-aware poster footer tag, falling back to the theme's tag."""
    badge = format_category_badge(pillar, fallback="")
    if badge and badge in PILLAR_FOOTER_TAGS:
        return PILLAR_FOOTER_TAGS[badge]
    return theme.get("footer_tag", "WAIT, REALLY?")


def _brand_text() -> str:
    value = os.getenv("POSTER_BRAND_TEXT", "").strip() or "JAYARAJ T"
    return "" if value.lower() == "none" else value


def _short_brand_text() -> str:
    full = _brand_text()
    return full.split("|")[0].strip() if full else ""


def render_slide(
    slide: dict,
    index: int,
    topic_title: str,
    output: Path,
    pillar: str = "",
    cover_image: Image.Image | None = None,
    theme: dict[str, Any] | None = None,
    brand_logo: Image.Image | None = None,
    brand_badge_bg: tuple[int, int, int] = (255, 255, 255),
    portrait_stage: bool = False,
) -> None:
    theme = theme or get_theme(topic_title)
    layout = theme.get("layout", "magazine_hero")
    image = Image.new("RGB", (WIDTH, HEIGHT), theme["bg"])

    if index == 1:
        _apply_fullbleed_photo_backdrop(
            image,
            cover_image,
            theme,
            dark_start_ratio=0.50,
            scrim_solid_ratio=1.0,
            dark_peak_alpha=195,
            top_bias=0.08 if portrait_stage else 0.14,
            top_vignette=False,
        )

        if brand_logo is not None:
            medallion_center = (205, 235) if layout == "bold_split" else (WIDTH - 200, 235)
            _paste_brand_logo_medallion(
                image, brand_logo, center=medallion_center, diameter=260, badge_bg=brand_badge_bg
            )

        _draw_editorial_divider(image, y=804)
        draw = ImageDraw.Draw(image)

        headline_text = _clean_display_headline(slide["headline"])
        highlight_text = slide.get("highlight")
        headline_font = font(80, bold=True, condensed=True)
        for size in (84, 78, 72, 66, 60, 54):
            candidate_font = font(size, bold=True, condensed=True)
            wrapped_lines = wrap_by_pixels(draw, headline_text.upper(), candidate_font, 944)
            headline_font = candidate_font
            if len(wrapped_lines) <= 4:
                break

        draw_highlighted_headline(
            draw,
            headline_text,
            highlight_text,
            y_start=840,
            max_width=944,
            selected_font=headline_font,
            normal_fill=theme["title"],
            accent_fill=theme["accent"],
            centered=True,
            line_gap=10,
            max_lines=4,
        )

        # Clean, minimal bottom swipe cue without heavy pill box
        is_howto = _is_howto_content(pillar, headline_text)
        cue_font = font(18, True)
        cue_text = "SWIPE FOR THE STEPS →" if is_howto else "SWIPE FOR MORE →"
        cb = draw.textbbox((0, 0), cue_text, font=cue_font)
        draw.text(
            ((WIDTH - (cb[2] - cb[0])) // 2, 1292),
            cue_text,
            font=cue_font,
            fill=theme["muted"],
        )
    else:
        # Slides 2-4: Real photo softly blurred in background + frosted dark glass card
        _apply_blurred_photo_backdrop(image, cover_image, theme)

        card_top, card_bottom = 108, 1244
        _paste_glass_card(
            image,
            (84, card_top, WIDTH - 84, card_bottom),
            radius=28,
            fill_rgba=theme["card_rgba"],
            outline_rgba=(255, 255, 255, 42),
            outline_width=2,
        )
        draw = ImageDraw.Draw(image)

        # Crisp accent top strip on card
        draw.rounded_rectangle((140, card_top, 310, card_top + 6), radius=3, fill=theme["accent"])

        is_howto = _is_howto_content(pillar, slide.get("headline", ""))
        step_label = ("HOW TO TRY IT" if is_howto else "THE TAKEAWAY") if index == 4 else f"PART 0{index - 1}"
        step_font = font(18, True)
        sb = draw.textbbox((0, 0), step_label, font=step_font)
        sw = (sb[2] - sb[0]) + 34

        headline_font = font(60, bold=True, condensed=True)
        head_lines = wrap_by_pixels(draw, _clean_display_headline(slide["headline"]).upper(), headline_font, 800)[:4]
        head_bbox = headline_font.getbbox("AG")
        head_block_h = len(head_lines) * ((head_bbox[3] - head_bbox[1]) + 14)

        footer_line_y = 1120
        body_limit_y = footer_line_y - 36
        body_font = font(42)
        body_line_gap = 22
        body_para_gap = 18
        body_height = 0
        # Reserve fixed badge (42) + gap (46) + headline + gap (24) + bar (6) + gap (42) = 160 + head_block_h
        max_body_area = max(140, (body_limit_y - (card_top + 48)) - (160 + head_block_h))
        for size, lg, pg in ((42, 22, 20), (38, 20, 18), (34, 18, 16), (30, 16, 14)):
            candidate_font = font(size)
            paragraphs = wrap_paragraphs(draw, slide["body"], candidate_font, 800)
            height_needed = measure_paragraphs_height(paragraphs, candidate_font, lg, pg)
            body_font, body_line_gap, body_para_gap, body_height = candidate_font, lg, pg, height_needed
            if height_needed <= max_body_area:
                break

        total_block_h = 42 + 46 + head_block_h + 24 + 6 + 42 + body_height
        available_block_h = max(0, (body_limit_y - (card_top + 48)))
        start_y = card_top + 48 + max(0, (available_block_h - total_block_h) // 2)

        draw.rounded_rectangle((140, start_y, 140 + sw, start_y + 42), radius=10, fill=theme["accent"])
        draw.text((157, start_y + 11), step_label, font=step_font, fill=theme["accent_text"])

        y = draw_highlighted_headline(
            draw,
            slide["headline"],
            slide.get("highlight"),
            y_start=start_y + 88,
            max_width=800,
            selected_font=headline_font,
            normal_fill=theme["title"],
            accent_fill=theme["accent"],
            centered=False,
            x_left=140,
            line_gap=14,
            max_lines=4,
            shadow=False,
        )

        bar_y = y + 24
        draw.rounded_rectangle((140, bar_y, 240, bar_y + 6), radius=3, fill=theme["accent"])

        body_top = bar_y + 42
        draw_wrapped(
            draw,
            slide["body"],
            (140, body_top),
            body_font,
            theme["body"],
            800,
            line_gap=body_line_gap,
            paragraph_gap=body_para_gap,
            max_y=body_limit_y,
        )

        draw.line((140, footer_line_y, WIDTH - 140, footer_line_y), fill=theme["outline"], width=2)
        footer_cue = "SAVE & SEND TO A FRIEND" if index == 4 else "SWIPE FOR MORE →"
        footer_font = font(20, True)
        draw.text((140, footer_line_y + 36), footer_cue, font=footer_font, fill=theme["accent"])

    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output, format="PNG", optimize=True)


def render_linkedin_poster(
    headline: str,
    body: str,
    topic_title: str,
    output: Path,
    pillar: str = "",
    cover_image: Image.Image | None = None,
    highlight: str | None = None,
    theme: dict[str, Any] | None = None,
    brand_logo: Image.Image | None = None,
    brand_badge_bg: tuple[int, int, int] = (255, 255, 255),
    portrait_stage: bool = False,
) -> None:
    """Render a full-bleed real-photo editorial magazine poster for LinkedIn."""
    theme = theme or get_theme(topic_title)
    layout = theme.get("layout", "magazine_hero")
    image = Image.new("RGB", (WIDTH, HEIGHT), theme["bg"])

    _apply_fullbleed_photo_backdrop(
        image,
        cover_image,
        theme,
        dark_start_ratio=0.48,
        scrim_solid_ratio=1.0,
        dark_peak_alpha=190,
        top_bias=0.08 if portrait_stage else 0.14,
        top_vignette=False,
    )

    if brand_logo is not None:
        _paste_brand_logo_medallion(
            image, brand_logo, center=(WIDTH - 175, 195), diameter=220, badge_bg=brand_badge_bg
        )
    _draw_editorial_divider(image, y=566)
    draw = ImageDraw.Draw(image)

    # Auto-size ALL-CAPS editorial headline
    headline_text = _clean_display_headline(headline)
    word_count = len(headline_text.split())
    base_size = 64 if word_count <= 8 else (56 if word_count <= 12 else 48)
    headline_font = font(base_size, bold=True, condensed=True)
    headline_x = 96 if layout == "bold_split" else 68
    headline_max_w = 908 if layout == "bold_split" else 944

    for size in range(base_size, 39, -2):
        candidate_font = font(size, bold=True, condensed=True)
        lines = wrap_by_pixels(draw, headline_text.upper(), candidate_font, headline_max_w)
        headline_font = candidate_font
        if len(lines) <= 3:
            break

    headline_y = 602
    y = draw_highlighted_headline(
        draw,
        headline_text,
        highlight,
        y_start=headline_y,
        max_width=headline_max_w,
        selected_font=headline_font,
        normal_fill=theme["title"],
        accent_fill=theme["accent"],
        centered=False,
        x_left=headline_x,
        line_gap=12,
        max_lines=3,
    )

    if layout == "bold_split":
        draw.rounded_rectangle((68, headline_y + 4, 78, max(y - 10, headline_y + 72)), radius=4, fill=theme["accent"])
        card_top = max(y + 24, 790)
    else:
        bar_y = max(y + 18, 774)
        draw.rounded_rectangle((68, bar_y, 172, bar_y + 5), radius=3, fill=theme["accent"])
        card_top = bar_y + 24

    # Translucent dark glass story card over the real photo
    card_bottom = 1260
    _paste_glass_card(
        image,
        (68, card_top, WIDTH - 68, card_bottom),
        radius=24,
        fill_rgba=theme["card_rgba"],
        outline_rgba=(255, 255, 255, 45),
        outline_width=2,
    )
    draw = ImageDraw.Draw(image)

    body_clean = body.strip()
    inner_top = card_top + 32
    inner_bottom = card_bottom - 30
    available_h = max(60, inner_bottom - inner_top)

    body_font = font(28)
    body_font_size = 28
    body_line_gap = 14
    body_para_gap = 18
    fitted_height = available_h
    max_lines: int | None = None

    for size, lg, pg in (
        (30, 15, 20),
        (28, 14, 18),
        (26, 13, 16),
        (24, 12, 15),
        (22, 11, 14),
        (20, 10, 12),
        (18, 9, 10),
        (16, 8, 9),
    ):
        candidate_font = font(size)
        paragraphs = wrap_paragraphs(draw, body_clean, candidate_font, 872)
        height_needed = measure_paragraphs_height(paragraphs, candidate_font, lg, pg)
        body_font, body_font_size, body_line_gap, body_para_gap = candidate_font, size, lg, pg
        fitted_height = height_needed
        if height_needed <= available_h:
            break
    else:
        bbox = body_font.getbbox("Ag")
        line_h = bbox[3] - bbox[1] + body_line_gap
        max_lines = max(1, int(available_h / line_h))

    extra_space = max(0, available_h - fitted_height)
    text_start_y = inner_top + min(30, extra_space // 3)
    print(f"LinkedIn poster theme: {theme['name']} ({layout}), body font size: {body_font_size}")

    draw_wrapped(
        draw,
        body_clean,
        (104, text_start_y),
        body_font,
        theme["body"],
        max_width=872,
        line_gap=body_line_gap,
        paragraph_gap=body_para_gap,
        max_lines=max_lines,
        end_on_sentence=True,
        max_y=inner_bottom,
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output, format="PNG", optimize=True)


def render_carousel(
    slides: list[dict],
    topic_title: str,
    pillar: str = "",
    cover_image: Image.Image | None = None,
    theme: dict[str, Any] | None = None,
    brand_logo: Image.Image | None = None,
    brand_badge_bg: tuple[int, int, int] = (255, 255, 255),
    portrait_stage: bool = False,
) -> list[str]:
    CAROUSEL_DIR.mkdir(parents=True, exist_ok=True)
    for stale in CAROUSEL_DIR.glob("slide_*.png"):
        stale.unlink(missing_ok=True)
    resolved_theme = theme or get_theme(topic_title)
    paths = []
    for index, slide in enumerate(slides, 1):
        path = CAROUSEL_DIR / f"slide_{index:02d}.png"
        render_slide(
            slide,
            index,
            topic_title,
            path,
            pillar,
            cover_image=cover_image,
            theme=resolved_theme,
            brand_logo=brand_logo if index == 1 else None,
            brand_badge_bg=brand_badge_bg,
            portrait_stage=portrait_stage,
        )
        paths.append(path.relative_to(ROOT).as_posix())
    return paths


def demo_content(topic: dict) -> dict[str, Any]:
    angle = topic.get("suggested_angle", "In 1989, soda literally got traded for submarines.")
    hook = topic.get("hook", "Pepsi once traded soda syrup for 17 submarines")
    takeaways = topic.get("key_takeaways", [])
    point1 = takeaways[0] if len(takeaways) > 0 else "The Soviet Union wanted Pepsi, but rubles were worthless abroad."
    point2 = takeaways[1] if len(takeaways) > 1 else "So they paid in warships, submarines, and a cruiser."
    return {
        "facebook": {
            "hook": hook,
            "highlight": "17 submarines",
            "body": f"{angle}\n\n{point1}\n\n{point2}",
            "cta": "What's the weirdest corporate deal you've ever heard of?",
            "hashtags": ["FunFacts", "WeirdHistory", "MarketingTrivia"],
            "image_search_query": "navy submarine ocean",
        },
    }


def render_facebook_poster(
    headline: str,
    body: str,
    topic_title: str,
    output: Path,
    pillar: str = "",
    cover_image: Image.Image | None = None,
    highlight: str | None = None,
    theme: dict[str, Any] | None = None,
    brand_logo: Image.Image | None = None,
    brand_badge_bg: tuple[int, int, int] = (255, 255, 255),
    portrait_stage: bool = False,
) -> None:
    """Render a clean 2-zone editorial Facebook poster (top hero photo + bottom crisp copy)."""
    theme = theme or get_theme(topic_title)
    bg_rgb = theme["bg_rgb"]
    accent_rgb = theme["accent_rgb"]
    hero_h = 720
    image = Image.new("RGB", (WIDTH, HEIGHT), bg_rgb)

    if cover_image is not None:
        hero = _grade_editorial_photo(
            _fit_cover_image(
                cover_image,
                WIDTH,
                hero_h,
                top_bias=0.12 if portrait_stage else 0.25,
            )
        )
        image.paste(hero, (0, 0))
    else:
        base = Image.new("RGBA", (WIDTH, hero_h), bg_rgb + (255,))
        glow = Image.new("RGBA", (WIDTH, hero_h), (0, 0, 0, 0))
        gdraw = ImageDraw.Draw(glow)
        gdraw.ellipse((WIDTH // 2 - 420, -100, WIDTH // 2 + 420, 520), fill=accent_rgb + (90,))
        gdraw.ellipse((-120, 180, 480, 680), fill=theme["secondary_rgb"] + (65,))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=120))
        image.paste(Image.alpha_composite(base, glow).convert("RGB"), (0, 0))

    # Smooth transition gradient from hero photo into solid dark editorial copy zone
    fade = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    fdraw = ImageDraw.Draw(fade)
    # Subtle top scrim only behind the pillar badge
    for y in range(150):
        t = 1.0 - (y / 150.0)
        fdraw.line((0, y, WIDTH, y), fill=(0, 0, 0, int(115 * (t ** 1.5))))
    fade_start = 480
    for y in range(fade_start, hero_h):
        t = (y - fade_start) / float(hero_h - fade_start)
        fdraw.line((0, y, WIDTH, y), fill=bg_rgb + (int(255 * (t ** 1.6)),))
    image = Image.alpha_composite(image.convert("RGBA"), fade).convert("RGB")

    if brand_logo is not None:
        _paste_brand_logo_medallion(
            image, brand_logo, center=(WIDTH - 135, 130), diameter=156, badge_bg=brand_badge_bg
        )

    # Top-left clean pillar badge pill
    badge_text = format_category_badge(pillar, fallback="INTERESTING FACTS")
    badge_font = font(21, bold=True)
    tmp_draw = ImageDraw.Draw(image)
    tb = tmp_draw.textbbox((0, 0), badge_text, font=badge_font)
    pill_w = (tb[2] - tb[0]) + 56
    pill_h = 46
    pill_box = (64, 48, 64 + pill_w, 48 + pill_h)
    _paste_glass_card(
        image,
        pill_box,
        radius=23,
        fill_rgba=(12, 14, 20, 195),
        outline_rgba=accent_rgb + (180,),
        outline_width=2,
    )
    draw = ImageDraw.Draw(image)
    draw.ellipse((84, 65, 96, 77), fill=theme["accent"])
    draw.text((106, 59), badge_text, font=badge_font, fill="#FFFFFF")

    # Editorial headline in the clean lower zone (never covering the photo's focal subject)
    headline_text = _clean_display_headline(headline)
    word_count = len(headline_text.split())
    base_size = 62 if word_count <= 8 else (54 if word_count <= 12 else 46)
    headline_font = font(base_size, bold=True, condensed=True)
    headline_max_w = WIDTH - 136
    for size in range(base_size, 39, -2):
        candidate_font = font(size, bold=True, condensed=True)
        lines = wrap_by_pixels(draw, headline_text.upper(), candidate_font, headline_max_w)
        headline_font = candidate_font
        if len(lines) <= 3:
            break

    headline_y = 668
    draw.rounded_rectangle((68, headline_y - 26, 152, headline_y - 19), radius=4, fill=theme["accent"])
    y = draw_highlighted_headline(
        draw,
        headline_text,
        highlight,
        y_start=headline_y,
        max_width=headline_max_w,
        selected_font=headline_font,
        normal_fill=theme["title"],
        accent_fill=theme["accent"],
        centered=False,
        x_left=68,
        line_gap=10,
        max_lines=3,
    )

    # Keep poster copy punchy (first 2 paragraphs max; full 3-paragraph story + CTA is in the caption)
    raw_paras = [p.strip() for p in re.split(r"\n+", body.strip()) if p.strip()]
    poster_body = "\n\n".join(raw_paras[:2]) if len(raw_paras) > 2 else body.strip()

    body_top = max(y + 26, 865)
    body_bottom_y = 1280
    available_h = max(80, body_bottom_y - body_top)

    body_font = font(28)
    body_line_gap = 14
    body_para_gap = 20
    max_lines: int | None = None
    for size, lg, pg in (
        (30, 15, 22),
        (28, 14, 20),
        (26, 13, 18),
        (24, 12, 16),
        (22, 11, 14),
    ):
        candidate_font = font(size)
        paragraphs = wrap_paragraphs(draw, poster_body, candidate_font, WIDTH - 136)
        height_needed = measure_paragraphs_height(paragraphs, candidate_font, lg, pg)
        body_font, body_line_gap, body_para_gap = candidate_font, lg, pg
        if height_needed <= available_h:
            break
    else:
        bbox = body_font.getbbox("Ag")
        line_h = bbox[3] - bbox[1] + body_line_gap
        max_lines = max(1, int(available_h / line_h))

    draw_wrapped(
        draw,
        poster_body,
        (68, body_top),
        body_font,
        theme["body"],
        max_width=WIDTH - 136,
        line_gap=body_line_gap,
        paragraph_gap=body_para_gap,
        max_lines=max_lines,
        end_on_sentence=True,
        max_y=body_bottom_y,
    )

    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output, format="PNG", optimize=True)


def _parse_iso_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def fetch_instagram_history(
    repo: str | None = None,
    *,
    timeout: int = 15,
) -> list[dict[str, Any]]:
    """Fetch content_history.json from the Instagram automation repository."""
    target_repo = (repo or os.getenv("INSTAGRAM_SOURCE_REPO") or INSTAGRAM_SOURCE_REPO).strip()
    if not target_repo or "/" not in target_repo:
        return []
    url = f"https://raw.githubusercontent.com/{target_repo}/main/data/publishing/content_history.json"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": PHOTO_USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        items = _normalize_history_list(raw)
        print(f"Fetched {len(items)} Instagram history item(s) from {target_repo}.")
        return items
    except Exception as exc:
        print(f"Warning: could not fetch Instagram history from {target_repo}: {exc}")
        return []


def pick_unposted_instagram_entry(
    ig_history: list[dict[str, Any]],
    fb_used_titles: set[str],
    fb_used_urls: set[str],
    *,
    now_utc: datetime | None = None,
    max_age_hours: int = INSTAGRAM_SYNC_MAX_AGE_HOURS,
    require_today_ist: bool = False,
) -> dict[str, Any] | None:
    """Return the newest Instagram topic not yet posted on Facebook."""
    now_dt = now_utc or datetime.now(timezone.utc)
    today_ist = now_dt.astimezone(IST_TZ).date()

    for entry in reversed(ig_history):
        if not isinstance(entry, dict):
            continue
        raw_title = str(entry.get("topic_title") or entry.get("title") or "").strip()
        if not raw_title:
            continue
        norm_title = _normalize_topic_title(raw_title)
        if not norm_title or _is_near_duplicate_title(norm_title, fb_used_titles):
            continue

        urls = [
            str(u).strip()
            for u in (entry.get("source_urls") or [])
            if isinstance(u, str) and u.strip().startswith("https://")
        ]
        if fb_used_urls and any(_normalize_url(u) in fb_used_urls for u in urls):
            continue

        gen_dt = _parse_iso_datetime(entry.get("generated_at"))
        if require_today_ist:
            if gen_dt is None or gen_dt.astimezone(IST_TZ).date() != today_ist:
                continue
        elif max_age_hours > 0 and gen_dt is not None:
            age_hours = (now_dt - gen_dt).total_seconds() / 3600.0
            if age_hours > max_age_hours or age_hours < -1.0:
                continue

        return {
            "topic_title": raw_title,
            "content_pillar": str(entry.get("content_pillar") or entry.get("pillar") or "AI FRONTIER").strip(),
            "generated_at": entry.get("generated_at"),
            "source_urls": urls,
        }
    return None


def resolve_instagram_mirror_entry(
    fb_used_titles: set[str],
    fb_used_urls: set[str],
    *,
    force_mirror: bool = False,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Mirror Instagram's topic on Sun/Tue/Thu (or when forced); always return IG history for dedup."""
    ig_history = fetch_instagram_history()
    now_ist = ist_now()
    is_sync_day = now_ist.weekday() in INSTAGRAM_SYNC_DAYS_IST

    if not is_sync_day and not force_mirror:
        return None, ig_history

    if not force_mirror and is_sync_day and 16 <= now_ist.hour <= 17 and now_ist.minute <= 15:
        has_today = pick_unposted_instagram_entry(
            ig_history, fb_used_titles, fb_used_urls, require_today_ist=True
        )
        wait_seconds = int(os.getenv("INSTAGRAM_SYNC_WAIT_SECONDS", str(INSTAGRAM_SYNC_WAIT_SECONDS)) or "0")
        deadline = time.monotonic() + max(0, wait_seconds)
        while has_today is None and wait_seconds > 0 and time.monotonic() < deadline:
            print("Waiting 20s for today's Instagram topic to land on main...")
            time.sleep(20)
            ig_history = fetch_instagram_history()
            has_today = pick_unposted_instagram_entry(
                ig_history, fb_used_titles, fb_used_urls, require_today_ist=True
            )
        if has_today is not None:
            return has_today, ig_history

    mirrored = pick_unposted_instagram_entry(
        ig_history,
        fb_used_titles,
        fb_used_urls,
        max_age_hours=0 if force_mirror else INSTAGRAM_SYNC_MAX_AGE_HOURS,
    )
    return mirrored, ig_history


def enrich_mirrored_topic(
    mirrored_entry: dict[str, Any],
    api_key: str,
    model: str,
) -> dict[str, Any]:
    """Populate structured topic context locked strictly to Instagram's mirrored title and URLs."""
    title = str(mirrored_entry["topic_title"]).strip()
    pillar = str(mirrored_entry.get("content_pillar") or "AI FRONTIER").strip()
    source_urls = [
        str(u).strip()
        for u in (mirrored_entry.get("source_urls") or [])
        if isinstance(u, str) and u.strip().startswith("https://")
    ]
    prompt = "\n".join([
        f"Research and structure this exact topic for a single Facebook editorial poster: {title}",
        f"Content pillar: {pillar}",
        f"Reference URLs: {', '.join(source_urls) if source_urls else 'none'}",
        "Keep the exact topic_title and content_pillar unchanged.",
        "Return ONLY a JSON object with keys: content_pillar, title, why_now, key_takeaways, suggested_angle, hook, image_search_query, featured_person, brand_name, brand_domain, source_urls.",
        "key_takeaways must be a list of 2 to 4 concrete, specific facts, steps, or numbers.",
        "hook must be under 13 words.",
        "image_search_query must be 2 to 4 concrete visual nouns for photography.",
        "Return valid JSON only.",
    ])
    try:
        raw = _post_gemini(api_key, model, prompt, use_search_grounding=True)
    except Exception:
        raw = {}

    if not isinstance(raw, dict):
        raw = {}

    key_takeaways = [
        str(item).strip()
        for item in (raw.get("key_takeaways") or [])
        if isinstance(item, str) and item.strip()
    ][:4]
    if len(key_takeaways) < 2:
        key_takeaways = [
            f"Key highlight from {title}.",
            f"Practical takeaway in {pillar}.",
        ]

    merged_urls = list(source_urls)
    for extra in raw.get("source_urls") or []:
        if isinstance(extra, str) and extra.startswith("https://") and extra not in merged_urls:
            merged_urls.append(extra)

    img_query = str(raw.get("image_search_query") or "").strip()
    if not img_query:
        img_query = " ".join(re.findall(r"[A-Za-z0-9]+", title)[:4]) or "technology studio"

    return {
        "content_pillar": pillar,
        "title": title,
        "why_now": str(raw.get("why_now") or f"Featured topic in {pillar}.").strip(),
        "key_takeaways": key_takeaways,
        "suggested_angle": str(raw.get("suggested_angle") or title).strip(),
        "hook": str(raw.get("hook") or title).strip(),
        "image_search_query": img_query,
        "featured_person": str(raw.get("featured_person") or "").strip(),
        "brand_name": str(raw.get("brand_name") or "").strip(),
        "brand_domain": str(raw.get("brand_domain") or "").strip(),
        "source_urls": merged_urls[:5],
    }


def _normalize_history_list(raw_history: Any) -> list[dict[str, Any]]:
    """Accept either a JSON list or legacy {"version": 1, "topics": [...]} dict."""
    if isinstance(raw_history, dict) and isinstance(raw_history.get("topics"), list):
        entries = raw_history["topics"]
    elif isinstance(raw_history, list):
        entries = raw_history
    else:
        raise ValueError("Publishing content history must be a JSON array or topics object.")

    normalized: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        item = dict(entry)
        if "topic_title" not in item and isinstance(item.get("title"), str):
            item["topic_title"] = item["title"]
        if "content_pillar" not in item and isinstance(item.get("pillar"), str):
            item["content_pillar"] = item["pillar"]
        normalized.append(item)
    return normalized


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a single 1080x1350 editorial Facebook poster.")
    parser.add_argument("--dry-run", action="store_true", help="Use deterministic sample copy; do not call APIs.")
    parser.add_argument(
        "--mirror-instagram",
        action="store_true",
        help="Force mirroring the latest unposted topic from social-media-automation-cloud.",
    )
    args = parser.parse_args()

    history = _normalize_history_list(load_json(CONTENT_HISTORY_FILE, []))
    ledger = load_json(LEDGER_FILE, {}) if LEDGER_FILE.exists() else {}
    force_mirror = bool(
        args.mirror_instagram
        or os.getenv("MIRROR_INSTAGRAM_TOPIC", "").strip().lower() in {"1", "true", "yes"}
    )
    mirrored_entry: dict[str, Any] | None = None

    if args.dry_run:
        topic = {
            "content_pillar": "BRAND CHAOS",
            "title": "Pepsi briefly owned one of the largest navies on Earth",
            "why_now": "One of the funniest corporate trades in modern history.",
            "key_takeaways": [
                "The Soviet Union wanted Pepsi, but their currency couldn't be traded internationally.",
                "So they struck a barter deal involving 17 submarines, a cruiser, a frigate, and a destroyer.",
            ],
            "suggested_angle": "In 1989, soda syrup was literally traded for a naval fleet.",
            "hook": "Pepsi once traded soda syrup for 17 submarines",
            "image_search_query": "navy submarine ocean",
            "source_urls": [],
        }
        content = validate_content(demo_content(topic))
        model_used = "deterministic-dry-run"
        api_key = ""
    else:
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        model = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
        if not api_key:
            raise ValueError("Missing GitHub Secret: GEMINI_API_KEY.")

        fb_used_titles, _, _ = collect_used_topics(history, ledger)
        fb_used_urls = collect_used_urls(history, ledger)
        if force_mirror:
            mirrored_entry, _ = resolve_instagram_mirror_entry(
                fb_used_titles, fb_used_urls, force_mirror=True
            )

        if mirrored_entry is not None:
            print(f"Mirroring Instagram topic: {mirrored_entry['topic_title']}")
            topic = enrich_mirrored_topic(mirrored_entry, api_key, model)
        else:
            live_signals = fetch_live_signals()
            topic = select_topic(history, api_key, model, ledger=ledger, live_signals=live_signals)

        content = request_gemini(api_key, model, topic)
        model_used = model

    fb = content["facebook"]
    theme = get_theme(topic.get("title", ""))
    brand_ctx = resolve_brand_visual_context(topic, fb["hook"])
    cover_image = (
        None
        if args.dry_run
        else fetch_cover_image(
            topic,
            fb.get("cover_image_prompt", ""),
            api_key=api_key,
            search_query=fb.get("image_search_query", ""),
            person_name=brand_ctx["person"],
        )
    )
    brand_logo = None if args.dry_run else fetch_brand_logo(brand_ctx)
    portrait_stage = cover_image is not None and bool(brand_ctx["person"])

    if CAROUSEL_DIR.exists():
        for stale in CAROUSEL_DIR.glob("slide_*.png"):
            stale.unlink(missing_ok=True)

    render_facebook_poster(
        headline=fb["hook"],
        body=fb["body"],
        topic_title=topic.get("title", ""),
        output=POSTER_PATH,
        pillar=topic.get("content_pillar", ""),
        cover_image=cover_image,
        highlight=fb.get("highlight"),
        theme=theme,
        brand_logo=brand_logo,
        brand_badge_bg=brand_ctx["badge_bg"],
        portrait_stage=portrait_stage,
    )
    poster_relative = POSTER_PATH.relative_to(ROOT).as_posix()

    hashtags = [h if h.startswith("#") else f"#{h}" for h in fb["hashtags"]]
    full_caption = f"{fb['hook']}\n\n{fb['body']}\n\n{fb['cta']}\n\n{' '.join(hashtags)}".strip()

    package = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "generated_not_published",
        "dry_run": bool(args.dry_run),
        "mirrored_from_instagram": bool(mirrored_entry is not None),
        "publishing_enabled": False,
        "source_topic": topic,
        "model": model_used,
        "theme": theme["name"],
        "layout": theme["layout"],
        "has_real_photo": cover_image is not None,
        "featured_person": brand_ctx["person"],
        "brand_logo_loaded": brand_logo is not None,
        "facebook": {
            "hook": fb["hook"],
            "highlight": fb.get("highlight", ""),
            "body": fb["body"],
            "cta": fb["cta"],
            "hashtags": hashtags,
            "caption": full_caption,
            "image_path": poster_relative,
            "image_paths": [poster_relative],
            "image_dimensions": f"{WIDTH}x{HEIGHT}",
        },
        "safety": {
            "published": False,
            "note": "Generation only. No social publishing is performed by this script.",
        },
    }
    save_json(CONTENT_FILE, package)
    if not args.dry_run:
        history.append({
            "generated_at": package["generated_at"],
            "topic_title": topic.get("title", ""),
            "content_pillar": topic.get("content_pillar", ""),
            "theme": theme["name"],
            "mirrored_from_instagram": bool(mirrored_entry is not None),
            "status": "generated_not_published",
            "source_urls": topic.get("source_urls", []),
        })
        save_json(CONTENT_HISTORY_FILE, history[-300:])

    print("Content generation completed.")
    print(f"Topic: {topic.get('title', '')}")
    print(f"Topic source: {'mirrored from Instagram' if mirrored_entry is not None else 'auto-generated'}")
    print(f"Pillar: {topic.get('content_pillar', '')}")
    print(f"Visual theme: {theme['name']} ({theme['layout']}), real photo: {cover_image is not None}")
    print(f"Facebook poster: 1 at {WIDTH}x{HEIGHT}")
    print(f"Package: {CONTENT_FILE.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"Content generation failed: {type(exc).__name__}: {exc}")
        sys.exit(1)
