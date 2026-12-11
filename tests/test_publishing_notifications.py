from __future__ import annotations

import unittest

import publishing_ledger as pl
import publishing_notifications as pn


class TestPublishingNotifications(unittest.TestCase):
    def test_format_status_summary_and_unresolved_count(self) -> None:
        ledger = pl.empty_ledger()
        summary_empty = pn.format_status_summary(ledger, heading="Run status")
        self.assertIn("no publishing attempt recorded", summary_empty)

        pkg = {
            "source_topic": {"title": "Sample Facebook Post"},
            "generated_at": "2026-12-11T10:00:00+00:00",
            "facebook": {"hook": "h", "body": "b", "cta": "c", "hashtags": ["#A"]},
        }
        fp, _ = pl.claim_facebook(ledger, pkg)
        self.assertEqual(pn.count_unresolved_entries(ledger), 1)

        pl.record_outcome(
            ledger,
            fp,
            status="submitted",
            external_id="100_200",
            permalink="https://www.facebook.com/100/posts/200",
        )
        self.assertEqual(pn.count_unresolved_entries(ledger), 0)
        summary = pn.format_status_summary(
            ledger,
            heading="Run status",
            run_url="https://github.com/org/repo/actions/runs/42",
        )
        self.assertIn("SUBMITTED", summary)
        self.assertIn("100_200", summary)
        self.assertIn("https://www.facebook.com/100/posts/200", summary)

    def test_send_webhook_requires_https(self) -> None:
        self.assertFalse(pn.send_webhook("hello", event="test", webhook_url=""))
        with self.assertRaises(ValueError):
            pn.send_webhook("hello", event="test", webhook_url="http://example.com/hook")
        with self.assertRaises(ValueError):
            pn.send_webhook("hello", event="test", webhook_url="https://user:pass@example.com/hook")
