from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import publishing_ledger as pl


def _sample_package(headline: str = "Headline A", generated_at: str = "2026-12-11T10:00:00+00:00") -> dict:
    return {
        "version": 1,
        "status": "generated_not_published",
        "dry_run": False,
        "generated_at": generated_at,
        "source_topic": {"title": "Test Topic Title"},
        "facebook": {
            "caption": "Caption text",
            "hashtags": ["#AI", "#Tech"],
            "slides": [
                {"headline": headline, "body": "Slide 1 body"},
                {"headline": "Slide 2", "body": "Slide 2 body"},
                {"headline": "Slide 3", "body": "Slide 3 body"},
                {"headline": "Slide 4", "body": "Slide 4 body"},
            ],
            "image_paths": [
                "data/publishing/carousel/slide_01.png",
                "data/publishing/carousel/slide_02.png",
                "data/publishing/carousel/slide_03.png",
                "data/publishing/carousel/slide_04.png",
            ],
            "image_path": "data/publishing/carousel/slide_01.png",
        },
    }


class TestPublishingLedger(unittest.TestCase):
    def test_fingerprint_ignores_volatile_timestamps_and_image_path(self) -> None:
        p1 = _sample_package(generated_at="2026-12-11T10:00:00+00:00")
        p2 = _sample_package(generated_at="2026-12-12T10:00:00+00:00")
        p2["facebook"]["image_path"] = "/tmp/other_card.png"
        p2["facebook"]["image_paths"] = ["/tmp/other_1.png"]
        self.assertEqual(pl.content_fingerprint(p1), pl.content_fingerprint(p2))

        p3 = _sample_package(headline="Different Slide Headline")
        self.assertNotEqual(pl.content_fingerprint(p1), pl.content_fingerprint(p3))

    def test_blocking_and_retry_statuses(self) -> None:
        pkg = _sample_package()
        ledger = pl.empty_ledger()

        allowed, status, fp = pl.publish_readiness(ledger, pkg)
        self.assertTrue(allowed)
        self.assertEqual(status, "pending")

        fp_claimed, entry = pl.claim_facebook(ledger, pkg, run_url="https://github.com/org/repo/actions/runs/1")
        self.assertEqual(fp_claimed, fp)
        self.assertEqual(entry["status"], "in_progress")
        self.assertEqual(entry["attempts"], 1)

        for blocking in ("in_progress", "submitted", "succeeded", "unknown"):
            pl.record_outcome(ledger, fp, status=blocking)
            allowed, current, _ = pl.publish_readiness(ledger, pkg)
            self.assertFalse(allowed, f"Expected {blocking} to block publishing")
            self.assertEqual(current, blocking)

        pl.record_outcome(ledger, fp, status="failed", error="HTTP 400 validation error")
        allowed, current, _ = pl.publish_readiness(ledger, pkg)
        self.assertTrue(allowed)
        self.assertEqual(current, "failed")

    def test_atomic_save_and_load(self) -> None:
        pkg = _sample_package()
        ledger = pl.empty_ledger()
        fp, _ = pl.claim_facebook(ledger, pkg)
        pl.record_outcome(
            ledger,
            fp,
            status="submitted",
            external_id="12345_67890",
            photo_id="67890",
            permalink="https://www.facebook.com/12345/posts/67890",
        )

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "publishing_ledger.json"
            pl.save_ledger(ledger, path)
            reloaded = pl.load_ledger(path)
            self.assertEqual(reloaded["items"][fp]["platforms"]["facebook"]["status"], "submitted")
            self.assertIn("test topic title", pl.recent_topic_titles(reloaded))

            bad_path = Path(tmp) / "bad.json"
            bad_path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                pl.load_ledger(bad_path)
            # Also validate empty_ledger version check
            bad_path.write_text(json.dumps({"version": 99, "items": {}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                pl.load_ledger(bad_path)
