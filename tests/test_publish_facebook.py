from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

import facebook_graph as fg
import publish_facebook as pf
import publishing_ledger as pl


def _write_test_package(root: Path, *, dry_run: bool = False) -> tuple[Path, Path]:
    img_path = root / "facebook_poster.png"
    Image.new("RGB", (1080, 1350), color=(12, 34, 56)).save(img_path, format="PNG")

    pkg = {
        "version": 1,
        "status": "generated_not_published",
        "dry_run": dry_run,
        "generated_at": "2026-12-11T11:30:00+00:00",
        "source_topic": {"title": "Direct Graph API Automation"},
        "facebook": {
            "hook": "Direct Graph API hook",
            "highlight": "Graph API",
            "body": "Body paragraph with specifics.",
            "cta": "Comment below?",
            "hashtags": ["#FacebookAutomation", "#Python"],
            "caption": "Direct Graph API hook\n\nBody paragraph with specifics.\n\nComment below?\n\n#FacebookAutomation #Python",
            "image_paths": [str(img_path)],
            "image_path": str(img_path),
        },
    }
    pkg_path = root / "latest_content.json"
    pkg_path.write_text(json.dumps(pkg), encoding="utf-8")
    return pkg_path, img_path


class TestPublishFacebook(unittest.TestCase):
    def test_dry_run_validates_package(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg_path, _ = _write_test_package(root, dry_run=True)
            ledger_path = root / "publishing_ledger.json"
            with patch.dict(os.environ, {"FB_PAGE_ID": "102345678901234"}, clear=False):
                code = pf.run_dry_run(package_file=pkg_path, ledger_path=ledger_path)
            self.assertEqual(code, 0)

    def test_publish_requires_opt_in_and_non_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg_path, _ = _write_test_package(root, dry_run=False)
            ledger_path = root / "publishing_ledger.json"

            with patch.dict(os.environ, {"ALLOW_FACEBOOK_PUBLISHING": "NO"}, clear=False):
                self.assertEqual(
                    pf.run_publish(package_file=pkg_path, ledger_path=ledger_path),
                    1,
                )

            (root / "dry").mkdir()
            dry_pkg_path, _ = _write_test_package(root / "dry", dry_run=True)
            with patch.dict(os.environ, {"ALLOW_FACEBOOK_PUBLISHING": "YES"}, clear=False):
                self.assertEqual(
                    pf.run_publish(package_file=dry_pkg_path, ledger_path=ledger_path),
                    1,
                )

    def test_publish_success_records_submitted_and_skips_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg_path, _ = _write_test_package(root, dry_run=False)
            ledger_path = root / "publishing_ledger.json"
            result_path = root / "last_publish_result.json"

            mock_client = MagicMock(spec=fg.FacebookGraphClient)
            mock_client.verify_page_access.return_value = {"id": "102345678901234", "name": "My Page"}
            mock_client.publish_multi_photo.return_value = {
                "photo_ids": ["991", "992", "993", "994"],
                "photo_id": "991",
                "post_id": "102345678901234_999",
                "external_id": "102345678901234_999",
                "permalink": "https://www.facebook.com/102345678901234/posts/999",
            }

            env = {
                "ALLOW_FACEBOOK_PUBLISHING": "YES",
                "FB_PAGE_ID": "102345678901234",
                "FB_PAGE_ACCESS_TOKEN": "EAAB_FAKE_TOKEN",
                "SKIP_GIT_CHECKPOINT": "1",
            }
            with patch.dict(os.environ, env, clear=False):
                code = pf.run_publish(
                    package_file=pkg_path,
                    ledger_path=ledger_path,
                    result_file=result_path,
                    client_factory=lambda *_: mock_client,
                )
                self.assertEqual(code, 0)
                mock_client.publish_multi_photo.assert_called_once()
                self.assertEqual(len(mock_client.publish_multi_photo.call_args.args[0]), 1)

                ledger = pl.load_ledger(ledger_path)
                fp = pl.content_fingerprint(json.loads(pkg_path.read_text(encoding="utf-8")))
                self.assertEqual(ledger["items"][fp]["platforms"]["facebook"]["status"], "submitted")
                self.assertTrue(result_path.is_file())

                # Second run with identical content must skip without calling publish_multi_photo again
                code_dup = pf.run_publish(
                    package_file=pkg_path,
                    ledger_path=ledger_path,
                    result_file=result_path,
                    client_factory=lambda *_: mock_client,
                )
                self.assertEqual(code_dup, 0)
                self.assertEqual(mock_client.publish_multi_photo.call_count, 1)

    def test_publish_marks_failed_on_4xx_and_unknown_on_5xx(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pkg_path, _ = _write_test_package(root, dry_run=False)
            ledger_path = root / "publishing_ledger.json"
            result_path = root / "last_publish_result.json"

            mock_client = MagicMock(spec=fg.FacebookGraphClient)
            mock_client.verify_page_access.return_value = {"id": "102345678901234", "name": "My Page"}
            mock_client.publish_multi_photo.side_effect = fg.FacebookGraphError(
                "HTTP 400: Invalid parameter",
                status_code=400,
                is_definite_non_publish=True,
            )

            env = {
                "ALLOW_FACEBOOK_PUBLISHING": "YES",
                "FB_PAGE_ID": "102345678901234",
                "FB_PAGE_ACCESS_TOKEN": "EAAB_FAKE_TOKEN",
                "SKIP_GIT_CHECKPOINT": "1",
            }
            with patch.dict(os.environ, env, clear=False):
                code = pf.run_publish(
                    package_file=pkg_path,
                    ledger_path=ledger_path,
                    result_file=result_path,
                    client_factory=lambda *_: mock_client,
                )
                self.assertEqual(code, 1)
                fp = pl.content_fingerprint(json.loads(pkg_path.read_text(encoding="utf-8")))
                self.assertEqual(
                    pl.load_ledger(ledger_path)["items"][fp]["platforms"]["facebook"]["status"],
                    "failed",
                )

                # Retry after failed -> 500 error becomes 'unknown' and blocks further auto-retries
                mock_client.publish_multi_photo.side_effect = fg.FacebookGraphError(
                    "HTTP 500: Server error",
                    status_code=500,
                    is_transient=True,
                    is_definite_non_publish=False,
                )
                code2 = pf.run_publish(
                    package_file=pkg_path,
                    ledger_path=ledger_path,
                    result_file=result_path,
                    client_factory=lambda *_: mock_client,
                )
                self.assertEqual(code2, 1)
                self.assertEqual(
                    pl.load_ledger(ledger_path)["items"][fp]["platforms"]["facebook"]["status"],
                    "unknown",
                )
                # Subsequent attempt must be blocked without calling publish_multi_photo
                code3 = pf.run_publish(
                    package_file=pkg_path,
                    ledger_path=ledger_path,
                    result_file=result_path,
                    client_factory=lambda *_: mock_client,
                )
                self.assertEqual(code3, 1)
                self.assertEqual(mock_client.publish_multi_photo.call_count, 2)

    def test_same_slot_blocks_new_content_and_next_slot_allows_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger_path = root / "publishing_ledger.json"
            result_path = root / "last_publish_result.json"

            mock_client = MagicMock(spec=fg.FacebookGraphClient)
            mock_client.verify_page_access.return_value = {"id": "102345678901234", "name": "My Page"}
            mock_client.publish_multi_photo.return_value = {
                "photo_id": "991",
                "post_id": "102345678901234_999",
                "external_id": "102345678901234_999",
                "permalink": "https://www.facebook.com/102345678901234/posts/999",
            }

            env = {
                "ALLOW_FACEBOOK_PUBLISHING": "YES",
                "FB_PAGE_ID": "102345678901234",
                "FB_PAGE_ACCESS_TOKEN": "EAAB_FAKE_TOKEN",
                "SKIP_GIT_CHECKPOINT": "1",
            }
            pkg_am, _ = _write_test_package(root, dry_run=False)
            with patch.dict(os.environ, env, clear=False):
                self.assertEqual(
                    pf.run_publish(
                        package_file=pkg_am,
                        ledger_path=ledger_path,
                        result_file=result_path,
                        client_factory=lambda *_: mock_client,
                        slot="am",
                    ),
                    0,
                )

                # A brand-new topic in the same morning slot must not post.
                other = root / "other"
                other.mkdir()
                pkg_dup, _ = _write_test_package(other, dry_run=False)
                data = json.loads(pkg_dup.read_text(encoding="utf-8"))
                data["source_topic"]["title"] = "Different Topic"
                data["facebook"]["hook"] = "Different hook"
                data["facebook"]["caption"] = "Different hook\n\nBody\n\nCTA"
                pkg_dup.write_text(json.dumps(data), encoding="utf-8")

                self.assertEqual(
                    pf.run_publish(
                        package_file=pkg_dup,
                        ledger_path=ledger_path,
                        result_file=result_path,
                        client_factory=lambda *_: mock_client,
                        slot="am",
                    ),
                    0,
                )
                self.assertEqual(mock_client.publish_multi_photo.call_count, 1)

                # Evening slot on the same day may publish.
                self.assertEqual(
                    pf.run_publish(
                        package_file=pkg_dup,
                        ledger_path=ledger_path,
                        result_file=result_path,
                        client_factory=lambda *_: mock_client,
                        slot="pm",
                    ),
                    0,
                )
                self.assertEqual(mock_client.publish_multi_photo.call_count, 2)
                ledger = pl.load_ledger(ledger_path)
                self.assertEqual(ledger["schedule"][f"{pl.ist_now().date().isoformat()}:am"]["status"], "submitted")
                self.assertEqual(ledger["schedule"][f"{pl.ist_now().date().isoformat()}:pm"]["status"], "submitted")

    def test_history_entry_marked_failed_then_submitted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            history_path = root / "content_history.json"
            history_path.write_text(
                json.dumps([{"topic_title": "Topic A", "status": "generated_not_published"}]),
                encoding="utf-8",
            )
            self.assertTrue(pf.mark_history_status("Topic A", "failed", path=history_path, fingerprint="abc"))
            entries = json.loads(history_path.read_text(encoding="utf-8"))
            self.assertEqual(entries[0]["status"], "failed")
            self.assertEqual(entries[0]["content_fingerprint"], "abc")
            self.assertFalse(pf.mark_history_status("Missing Topic", "failed", path=history_path))
