from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import generate_content as gc
import publishing_ledger as pl


class TestGenerateContent(unittest.TestCase):
    def test_dry_run_main_renders_four_1080x1350_slides(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content_file = root / "latest_content.json"
            history_file = root / "content_history.json"
            ledger_file = root / "publishing_ledger.json"
            carousel_dir = root / "carousel"

            with (
                patch.object(gc, "ROOT", root),
                patch.object(gc, "CONTENT_FILE", content_file),
                patch.object(gc, "CONTENT_HISTORY_FILE", history_file),
                patch.object(gc, "LEDGER_FILE", ledger_file),
                patch.object(gc, "CAROUSEL_DIR", carousel_dir),
                patch.object(sys, "argv", ["generate_content.py", "--dry-run"]),
            ):
                code = gc.main()

            self.assertEqual(code, 0)
            self.assertTrue(content_file.is_file())
            self.assertFalse(history_file.exists())

            pkg = json.loads(content_file.read_text(encoding="utf-8"))
            self.assertTrue(pkg["dry_run"])
            self.assertEqual(pkg["status"], "generated_not_published")

            fb = pkg["facebook"]
            self.assertEqual(len(fb["slides"]), 4)
            self.assertEqual(len(fb["image_paths"]), 4)
            self.assertIn("#FunFacts", fb["caption"])

            for rel in fb["image_paths"]:
                slide_path = root / rel
                self.assertTrue(slide_path.is_file(), f"Missing slide {slide_path}")
                with Image.open(slide_path) as img:
                    self.assertEqual(img.size, (1080, 1350))

    def test_dedup_history_ledger_and_live_signals(self) -> None:
        history = gc._normalize_history_list(
            {
                "version": 1,
                "topics": [
                    {
                        "title": "Claude Code Workflows for Faster Reviews",
                        "pillar": "AI FRONTIER",
                        "source_urls": ["https://example.com/claude-reviews?utm_source=x"],
                    }
                ],
            }
        )
        ledger = pl.empty_ledger()
        pl.claim_facebook(
            ledger,
            {
                "source_topic": {"title": "Ledger Covered Story"},
                "facebook": {"caption": "cap", "hashtags": ["#A"], "slides": []},
            },
        )
        used_titles, recent_titles, _ = gc.collect_used_topics(history, ledger)
        used_urls = gc.collect_used_urls(history, ledger)
        self.assertIn("claude code workflows for faster reviews", used_titles)
        self.assertIn("ledger covered story", used_titles)
        self.assertIn("Claude Code Workflows for Faster Reviews", recent_titles)

        signals = [
            {"source": "HN", "title": "Claude Code Workflows for Faster Reviews", "url": "https://other.com/1"},
            {"source": "HN", "title": "Another title", "url": "https://example.com/claude-reviews"},
            {"source": "HN", "title": "Fresh Anthropic Release", "url": "https://anthropic.com/news/fresh"},
        ]
        fresh = gc.filter_fresh_live_signals(signals, used_titles, used_urls)
        self.assertEqual(len(fresh), 1)
        self.assertEqual(fresh[0]["title"], "Fresh Anthropic Release")

    def test_validate_content_rejects_slop_and_validates_cliches(self) -> None:
        slop = {
            "linkedin": {"hook": "Welcome to the future", "body": "Body", "cta": "Q?", "hashtags": ["AI"]},
            "instagram": {
                "caption": "This is a game-changer!",
                "hashtags": ["AI"],
                "slides": [
                    {"headline": "ONE", "body": "B1"},
                    {"headline": "TWO", "body": "B2"},
                    {"headline": "THREE", "body": "B3"},
                    {"headline": "FOUR", "body": "B4"},
                ],
            },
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
