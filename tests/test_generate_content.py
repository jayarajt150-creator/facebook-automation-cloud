from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import generate_content as gc
import publishing_ledger as pl


class TestGenerateContent(unittest.TestCase):
    def test_dry_run_renders_1080x1350_card_and_valid_package(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content_file = root / "latest_content.json"
            history_file = root / "content_history.json"
            ledger_file = root / "publishing_ledger.json"
            card_path = root / "media" / "facebook_card.png"

            pkg = gc.generate_content_package(
                dry_run=True,
                content_file=content_file,
                history_file=history_file,
                ledger_file=ledger_file,
                card_path=card_path,
            )
            self.assertTrue(pkg["dry_run"])
            self.assertEqual(pkg["status"], "generated_not_published")
            self.assertTrue(content_file.is_file())
            self.assertTrue(card_path.is_file())
            self.assertFalse(history_file.exists())

            with Image.open(card_path) as img:
                self.assertEqual(img.size, (1080, 1350))

    def test_known_topic_titles_deduplicates_history_and_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            history_file = root / "content_history.json"
            ledger_file = root / "publishing_ledger.json"

            history_file.write_text(
                json.dumps({"version": 1, "topics": [{"title": "Old  History   Topic"}]}),
                encoding="utf-8",
            )
            ledger = pl.empty_ledger()
            pkg = {
                "source_topic": {"title": "Ledger Covered Topic"},
                "facebook": {"hook": "h", "body": "b", "cta": "c", "hashtags": ["#A"]},
            }
            pl.claim_facebook(ledger, pkg)
            pl.save_ledger(ledger, ledger_file)

            known = gc.known_topic_titles(history_file, ledger_file)
            self.assertIn("old history topic", known)
            self.assertIn("ledger covered topic", known)

    def test_generate_post_with_gemini_falls_back_on_error(self) -> None:
        good_payload = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "topic_title": "Fresh Fallback Topic",
                                        "pillar_badge": "AI TOOLBOX",
                                        "card_headline": "Smart Automation Headline",
                                        "card_subtext": "Useful takeaway for daily readers.",
                                        "image_query": "modern desk lamp",
                                        "hook": "Here is something useful.",
                                        "body": "Detailed practical steps here.",
                                        "cta": "Have you tried this?",
                                        "hashtags": ["AI", "Automation"],
                                    }
                                )
                            }
                        ]
                    }
                }
            ]
        }

        with patch.object(
            gc,
            "_call_gemini_generate",
            side_effect=[RuntimeError("grounding unsupported"), good_payload],
        ) as mock_call:
            result = gc.generate_post_with_gemini(
                "AIzaFakeKey123456",
                "AI TOOLBOX: Tools",
                {"already covered"},
                primary_model="gemini-3.8-flash",
                fallback_models=["gemini-3.5-flash-lite"],
            )
            self.assertEqual(mock_call.call_count, 2)
            self.assertEqual(result["topic_title"], "Fresh Fallback Topic")
            self.assertFalse(result["_grounded"])

    def test_generate_post_with_gemini_discovers_models_on_404(self) -> None:
        good_payload = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "topic_title": "Discovered Model Topic",
                                        "pillar_badge": "AI FRONTIER",
                                        "card_headline": "Discovered Headline",
                                        "card_subtext": "Discovered subtext.",
                                        "image_query": "neon tech",
                                        "hook": "Opening hook.",
                                        "body": "Helpful body.",
                                        "cta": "Thoughts?",
                                        "hashtags": ["AI", "Tech"],
                                    }
                                )
                            }
                        ]
                    }
                }
            ]
        }

        with (
            patch.object(
                gc,
                "_call_gemini_generate",
                side_effect=[
                    RuntimeError("Gemini gemini-old failed (HTTP 404): not found"),
                    RuntimeError("Gemini gemini-old failed (HTTP 404): not found"),
                    good_payload,
                ],
            ) as mock_call,
            patch.object(
                gc,
                "discover_gemini_flash_models",
                return_value=["gemini-3.8-flash"],
            ) as mock_discover,
        ):
            result = gc.generate_post_with_gemini(
                "AIzaFakeKey123456",
                "AI FRONTIER: News",
                set(),
                primary_model="gemini-old",
                fallback_models=[],
            )
            mock_discover.assert_called_once()
            self.assertEqual(mock_call.call_count, 3)
            self.assertEqual(result["_model_used"], "gemini-3.8-flash")
            self.assertEqual(result["topic_title"], "Discovered Model Topic")
