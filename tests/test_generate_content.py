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
import publishing_ledger as pl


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

    def test_validate_content_rejects_engagement_bait_and_outbound_urls(self) -> None:
        bait = {
            "facebook": {
                "hook": "Why airplanes dim cabin lights on landing",
                "highlight": "dim cabin lights",
                "body": "Cabin crews dim lights before landing so your eyes adapt to darkness in seconds.",
                "cta": "Like if you agree and tag a friend!",
                "hashtags": ["AviationFacts", "DidYouKnow"],
            }
        }
        with self.assertRaises(ValueError):
            gc.validate_content(bait)

        with_link = {
            "facebook": {
                "hook": "Why airplanes dim cabin lights on landing",
                "highlight": "dim cabin lights",
                "body": "Read more at https://example.com/aviation about night vision adaptation.",
                "cta": "Have you ever wondered why they do this?",
                "hashtags": ["AviationFacts", "DidYouKnow", "Travel", "ExtraTag"],
            }
        }
        with self.assertRaises(ValueError):
            gc.validate_content(with_link)

        clean = {
            "facebook": {
                "hook": "Why airplanes dim cabin lights on landing",
                "highlight": "dim cabin lights",
                "body": "Cabin crews dim lights before landing so your eyes adapt to darkness in seconds.",
                "cta": "Have you ever wondered why they do this before touchdown?",
                "hashtags": ["AviationFacts", "DidYouKnow", "Travel", "ExtraTag"],
            }
        }
        validated = gc.validate_content(clean)
        self.assertEqual(len(validated["facebook"]["hashtags"]), 3)

    def test_photo_relevance_gate_rejects_conference_and_unrelated_photos(self) -> None:
        ok_bad, score_bad = gc._is_relevant_photo_meta(
            "CGIAR Science Week - With science we can - person speaking at podium",
            "person speaking microphone laptop",
        )
        self.assertFalse(ok_bad)
        self.assertEqual(score_bad, 0)

        ok_good, score_good = gc._is_relevant_photo_meta(
            "Studio condenser microphone next to laptop on desk",
            "person speaking microphone laptop",
        )
        self.assertTrue(ok_good)
        self.assertGreaterEqual(score_good, 2)

    def test_editorial_photo_quality_filter_rejects_dark_void_and_dark_bw(self) -> None:
        pitch_black = Image.new("RGB", (400, 400), color=(8, 8, 8))
        self.assertFalse(gc._is_usable_editorial_photo(pitch_black))

        gloomy_bw = Image.new("RGB", (400, 400), color=(55, 55, 55))
        self.assertFalse(gc._is_usable_editorial_photo(gloomy_bw))

        vivid_photo = Image.new("RGB", (400, 400), color=(45, 130, 195))
        self.assertTrue(gc._is_usable_editorial_photo(vivid_photo))

    def test_fetch_person_portrait_accepts_390x520_wikipedia_portrait(self) -> None:
        import io

        buf = io.BytesIO()
        Image.new("RGB", (390, 520), color=(40, 50, 60)).save(buf, format="JPEG")
        jpg_bytes = buf.getvalue()

        wiki_json = json.dumps({
            "query": {
                "pages": {
                    "22476815": {
                        "title": "Sam Altman",
                        "thumbnail": {
                            "source": "https://upload.wikimedia.org/wikipedia/commons/sam_altman.jpg",
                            "width": 390,
                            "height": 520,
                        },
                    }
                }
            }
        }).encode("utf-8")

        class _FakeResp:
            def __init__(self, payload: bytes, ctype: str):
                self._payload = payload
                self.headers = {"Content-Type": ctype}

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, *_args) -> bytes:
                return self._payload

        with patch(
            "urllib.request.urlopen",
            side_effect=[
                _FakeResp(wiki_json, "application/json"),
                _FakeResp(jpg_bytes, "image/jpeg"),
            ],
        ):
            img = gc.fetch_person_portrait("Sam Altman")
            self.assertIsNotNone(img)
            assert img is not None
            self.assertEqual(img.size, (390, 520))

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
