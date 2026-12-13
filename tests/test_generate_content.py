from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import generate_content as gc


class TestGenerateContent(unittest.TestCase):
    def test_dry_run_main_renders_single_1080x1350_poster(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content_file = root / "latest_content.json"
            history_file = root / "content_history.json"
            ledger_file = root / "publishing_ledger.json"
            carousel_dir = root / "carousel"
            poster_dir = root / "poster"
            poster_path = poster_dir / "facebook_poster.png"

            carousel_dir.mkdir(parents=True)
            stale_slide = carousel_dir / "slide_01.png"
            stale_slide.write_bytes(b"stale")

            with (
                patch.object(gc, "ROOT", root),
                patch.object(gc, "CONTENT_FILE", content_file),
                patch.object(gc, "CONTENT_HISTORY_FILE", history_file),
                patch.object(gc, "LEDGER_FILE", ledger_file),
                patch.object(gc, "CAROUSEL_DIR", carousel_dir),
                patch.object(gc, "POSTER_DIR", poster_dir),
                patch.object(gc, "POSTER_PATH", poster_path),
                patch.object(sys, "argv", ["generate_content.py", "--dry-run"]),
            ):
                code = gc.main()

            self.assertEqual(code, 0)
            self.assertTrue(content_file.is_file())
            self.assertFalse(history_file.exists())
            self.assertFalse(stale_slide.exists())

            pkg = json.loads(content_file.read_text(encoding="utf-8"))
            self.assertTrue(pkg["dry_run"])
            self.assertEqual(pkg["status"], "generated_not_published")
            self.assertIn(pkg["publish_slot"], {"am", "pm"})

            fb = pkg["facebook"]
            self.assertEqual(len(fb["image_paths"]), 1)
            self.assertEqual(fb["image_path"], fb["image_paths"][0])
            self.assertTrue(fb["hook"])
            self.assertTrue(fb["body"])
            self.assertTrue(fb["cta"])
            self.assertIn("#FunFacts", fb["caption"])
            self.assertTrue(poster_path.is_file())

            with Image.open(poster_path) as img:
                self.assertEqual(img.size, (1080, 1350))

    def test_pick_unposted_instagram_entry_filters_used_and_age(self) -> None:
        now_utc = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
        ig_history = [
            {
                "topic_title": "Old Topic From Last Week",
                "content_pillar": "AI FRONTIER",
                "generated_at": "2026-12-01T11:30:00+00:00",
                "source_urls": ["https://example.com/old"],
            },
            {
                "topic_title": "NVIDIA Just Released Reflex 2",
                "content_pillar": "GAMING LORE",
                "generated_at": "2026-12-10T11:31:00+00:00",
                "source_urls": ["https://www.theverge.com/news/reflex-2"],
            },
            {
                "topic_title": "Already Posted On Facebook",
                "content_pillar": "AI FRONTIER",
                "generated_at": "2026-12-11T11:30:00+00:00",
                "source_urls": ["https://example.com/already-posted"],
            },
        ]
        fb_used_titles = {"already posted on facebook"}
        fb_used_urls = set()

        picked = gc.pick_unposted_instagram_entry(
            ig_history, fb_used_titles, fb_used_urls, now_utc=now_utc, max_age_hours=36
        )
        self.assertIsNotNone(picked)
        assert picked is not None
        self.assertEqual(picked["topic_title"], "NVIDIA Just Released Reflex 2")

        # When URL already posted on Facebook, it must skip it and return None (since older is >36h)
        picked_url_skip = gc.pick_unposted_instagram_entry(
            ig_history,
            fb_used_titles,
            {gc._normalize_url("https://www.theverge.com/news/reflex-2")},
            now_utc=now_utc,
            max_age_hours=36,
        )
        self.assertIsNone(picked_url_skip)

        # require_today_ist=True rejects yesterday's 2026-12-10 entry
        picked_today = gc.pick_unposted_instagram_entry(
            ig_history,
            fb_used_titles,
            fb_used_urls,
            now_utc=now_utc,
            require_today_ist=True,
        )
        self.assertIsNone(picked_today)

    def test_fetch_instagram_history_uses_default_when_env_empty(self) -> None:
        class _FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self) -> bytes:
                return b'[{"topic_title": "Test IG Topic", "content_pillar": "AI FRONTIER"}]'

        with (
            patch.dict("os.environ", {"INSTAGRAM_SOURCE_REPO": ""}, clear=False),
            patch("urllib.request.urlopen", return_value=_FakeResp()) as mock_open,
        ):
            items = gc.fetch_instagram_history()
            mock_open.assert_called_once()
            req_url = mock_open.call_args.args[0].full_url
            self.assertIn(gc.INSTAGRAM_SOURCE_REPO, req_url)
            self.assertEqual(items[0]["topic_title"], "Test IG Topic")

    def test_validate_content_rejects_slop_and_validates_cliches(self) -> None:
        slop = {
            "facebook": {
                "hook": "Welcome to the future",
                "highlight": "the future",
                "body": "This is a game-changer!",
                "cta": "Thoughts?",
                "hashtags": ["AI"],
            }
        }
        with self.assertRaises(ValueError):
            gc.validate_content(slop)

        cliche_topic = {
            "content_pillar": "WEIRD FACTS",
            "title": "The Great Emu War in Australia",
            "why_now": "Fun history",
            "key_takeaways": ["Point 1", "Point 2"],
            "suggested_angle": "Angle",
            "hook": "Australia lost a war to birds",
            "source_urls": [],
        }
        with self.assertRaises(ValueError):
            gc._validate_topic(cliche_topic, set())

    def test_photo_relevance_rejects_unrelated_stock(self) -> None:
        candidates = [
            ("https://example.com/soldiers.jpg", "soldiers standing in formation waiting"),
            ("https://example.com/wrong.jpg", "military training field"),
            ("https://example.com/phone.jpg", "person waiting with a phone in hand"),
        ]
        ranked = gc._rank_photo_candidates("waiting person phone", candidates)
        self.assertEqual(ranked, ["https://example.com/phone.jpg"])

        # A single-word query only needs that word in the metadata.
        self.assertTrue(gc._photo_is_relevant("submarine", "submarine at sea"))
        self.assertFalse(gc._photo_is_relevant("submarine", "soldiers standing"))

        # Two-word queries need both nouns, so a partial match is rejected.
        self.assertFalse(gc._photo_is_relevant("gaming controller", "gaming keyboard"))
        self.assertTrue(gc._photo_is_relevant("gaming controller", "gaming controller on desk"))

    def test_failed_entries_release_topic_for_regeneration(self) -> None:
        history = [
            {"topic_title": "Failed Topic", "status": "failed", "source_urls": ["https://example.com/failed"]},
            {"topic_title": "Posted Topic", "status": "submitted", "source_urls": ["https://example.com/posted"]},
        ]
        ledger = {
            "items": {
                "a": {
                    "source_topic": "Ledger Failed Topic",
                    "source_urls": ["https://example.com/ledger-failed"],
                    "platforms": {"facebook": {"status": "failed"}},
                },
                "b": {
                    "source_topic": "Ledger Posted Topic",
                    "platforms": {"facebook": {"status": "submitted"}},
                },
            }
        }
        used, _, _ = gc.collect_used_topics(history, ledger)
        self.assertNotIn("failed topic", used)
        self.assertNotIn("ledger failed topic", used)
        self.assertIn("posted topic", used)
        self.assertIn("ledger posted topic", used)

        used_urls = gc.collect_used_urls(history, ledger)
        self.assertNotIn("example.com/failed", used_urls)
        self.assertIn("example.com/posted", used_urls)

    def test_morning_slot_never_mirrors_instagram(self) -> None:
        ig_entry = {
            "topic_title": "Mirrored Topic",
            "content_pillar": "AI FRONTIER",
            "generated_at": "2026-12-13T15:00:00+00:00",
            "source_urls": ["https://example.com/mirror"],
        }
        morning = datetime(2026, 12, 13, 9, 0, tzinfo=gc.IST_TZ)  # Sunday sync day, am slot
        evening = datetime(2026, 12, 13, 17, 0, tzinfo=gc.IST_TZ)

        with (
            patch.object(gc, "ist_now", return_value=morning),
            patch.object(gc, "fetch_instagram_history", return_value=[ig_entry]),
        ):
            entry, history = gc.resolve_instagram_mirror_entry(set(), set(), slot="am")
            self.assertIsNone(entry)
            self.assertEqual(len(history), 1)

        with (
            patch.object(gc, "ist_now", return_value=evening),
            patch.object(gc, "fetch_instagram_history", return_value=[ig_entry]),
        ):
            entry, _ = gc.resolve_instagram_mirror_entry(set(), set(), slot="pm")
            self.assertIsNotNone(entry)
            assert entry is not None
            self.assertEqual(entry["topic_title"], "Mirrored Topic")

    def test_post_gemini_discovers_models_on_404(self) -> None:
        with (
            patch.object(
                gc,
                "_post_gemini_once",
                side_effect=[
                    RuntimeError("Gemini API returned HTTP 404: not found"),
                    RuntimeError("Gemini API returned HTTP 404: not found"),
                    RuntimeError("Gemini API returned HTTP 404: not found"),
                    {"title": "Fresh Discovered Topic"},
                ],
            ) as mock_once,
            patch.object(
                gc,
                "discover_gemini_flash_models",
                return_value=["gemini-3.8-flash"],
            ) as mock_discover,
            patch.dict("os.environ", {"GEMINI_FALLBACK_MODELS": "gemini-old-2,gemini-old-3"}, clear=False),
        ):
            res = gc._post_gemini("AIzaFakeKey123456", "gemini-old-1", "prompt", use_search_grounding=False)
            mock_discover.assert_called_once()
            self.assertEqual(mock_once.call_count, 4)
            self.assertEqual(res["title"], "Fresh Discovered Topic")
