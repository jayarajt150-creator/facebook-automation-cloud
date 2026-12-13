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
            "hook": headline,
            "body": "Body text",
            "cta": "Question?",
            "caption": f"{headline}\n\nBody text\n\nQuestion?\n\n#AI #Tech",
            "hashtags": ["#AI", "#Tech"],
            "image_paths": ["data/publishing/poster/facebook_poster.png"],
            "image_path": "data/publishing/poster/facebook_poster.png",
        },
    }


class TestPublishingLedger(unittest.TestCase):
    def test_fingerprint_ignores_volatile_timestamps_and_image_path(self) -> None:
        p1 = _sample_package(generated_at="2026-12-11T10:00:00+00:00")
        p2 = _sample_package(generated_at="2026-12-12T10:00:00+00:00")
        p2["facebook"]["image_path"] = "/tmp/other_poster.png"
        p2["facebook"]["image_paths"] = ["/tmp/other_poster.png"]
        self.assertEqual(pl.content_fingerprint(p1), pl.content_fingerprint(p2))

        p3 = _sample_package(headline="Different Poster Hook")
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

    def test_one_post_per_slot_and_two_slots_per_day(self) -> None:
        from datetime import datetime, timezone

        morning = datetime(2026, 12, 13, 4, 0, tzinfo=timezone.utc)   # 09:30 IST
        evening = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)  # 17:30 IST
        ledger = pl.empty_ledger()

        key_am = pl.claim_slot(ledger, "fp-am", slot="auto", now=morning)
        self.assertEqual(key_am, "2026-12-13:am")
        pl.record_slot_outcome(ledger, key_am, status="submitted", external_id="1_2")

        # Duplicate morning trigger is blocked, even though the fingerprint is new.
        allowed, status, key = pl.slot_publish_readiness(ledger, "am", now=morning)
        self.assertFalse(allowed)
        self.assertEqual(status, "submitted")
        self.assertEqual(key, "2026-12-13:am")
        with self.assertRaises(RuntimeError):
            pl.claim_slot(ledger, "fp-am-2", slot="am", now=morning)

        # Evening slot remains available on the same IST day.
        allowed_evening, _, _ = pl.slot_publish_readiness(ledger, "pm", now=evening)
        self.assertTrue(allowed_evening)
        pl.claim_slot(ledger, "fp-pm", slot="pm", now=evening)

    def test_failed_slot_allows_retry_and_prune_drops_old_entries(self) -> None:
        from datetime import datetime, timedelta, timezone

        day = datetime(2026, 12, 13, 4, 0, tzinfo=timezone.utc)
        ledger = pl.empty_ledger()
        key = pl.claim_slot(ledger, "fp", slot="am", now=day)
        pl.record_slot_outcome(ledger, key, status="failed", error="HTTP 400 invalid")
        allowed, status, _ = pl.slot_publish_readiness(ledger, "am", now=day)
        self.assertTrue(allowed)
        self.assertEqual(status, "failed")

        old_day = day - timedelta(days=90)
        self.assertLess(old_day, day)
        ledger["schedule"]["2026-01-01:pm"] = {"status": "submitted", "fingerprint": "old"}
        removed = pl.prune_slots(ledger, now=day)
        self.assertEqual(removed, 1)
        self.assertNotIn("2026-01-01:pm", ledger["schedule"])
        self.assertIn(key, ledger["schedule"])
