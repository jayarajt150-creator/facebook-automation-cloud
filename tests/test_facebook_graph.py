from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import requests
from PIL import Image

import facebook_graph as fg


def _make_response(status_code: int, payload: dict | str) -> MagicMock:
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status_code
    resp.ok = 200 <= status_code < 300
    if isinstance(payload, dict):
        resp.json.return_value = payload
        resp.text = json.dumps(payload)
    else:
        resp.json.side_effect = ValueError("not json")
        resp.text = payload
    return resp


def _create_png(path: Path, size: tuple[int, int] = (100, 100)) -> Path:
    img = Image.new("RGB", size, color=(20, 40, 60))
    img.save(path, format="PNG")
    return path


class TestFacebookGraph(unittest.TestCase):
    def test_validate_page_id_and_graph_version(self) -> None:
        self.assertEqual(fg.validate_page_id("102345678901234"), "102345678901234")
        with self.assertRaises(ValueError):
            fg.validate_page_id("not-numeric")
        with self.assertRaises(ValueError):
            fg.validate_page_id("123")

        self.assertEqual(fg.validate_graph_version("v22.0"), "v22.0")
        with self.assertRaises(ValueError):
            fg.validate_graph_version("22")

    def test_redact_secret_and_permalink(self) -> None:
        self.assertEqual(
            fg.redact_secret("token=EAAB123456789 failed", "EAAB123456789"),
            "token=[REDACTED] failed",
        )
        self.assertEqual(
            fg.build_post_permalink("111111", "111111_222222", "222222"),
            "https://www.facebook.com/111111/posts/222222",
        )
        self.assertEqual(
            fg.build_post_permalink("111111", None, "222222"),
            "https://www.facebook.com/photo/?fbid=222222",
        )

    def test_verify_page_access_success_and_auth_error(self) -> None:
        session = MagicMock(spec=requests.Session)
        session.get.return_value = _make_response(
            200,
            {"id": "102345678901234", "name": "Tech Brief", "link": "https://facebook.com/techbrief"},
        )
        client = fg.FacebookGraphClient("102345678901234", "EAAB_SECRET_TOKEN", session=session)
        info = client.verify_page_access()
        self.assertEqual(info["name"], "Tech Brief")
        self.assertIn("Authorization", session.get.call_args.kwargs["headers"])

        session.get.return_value = _make_response(
            401,
            {"error": {"message": "Invalid token EAAB_SECRET_TOKEN", "code": 190, "fbtrace_id": "abc"}},
        )
        with self.assertRaises(fg.FacebookGraphError) as ctx:
            client.verify_page_access()
        self.assertTrue(ctx.exception.is_auth_error)
        self.assertTrue(ctx.exception.is_definite_non_publish)
        self.assertNotIn("EAAB_SECRET_TOKEN", str(ctx.exception))

    def test_debug_token_checks_expiry_and_permissions(self) -> None:
        session = MagicMock(spec=requests.Session)
        session.get.return_value = _make_response(
            200,
            {
                "data": {
                    "is_valid": True,
                    "type": "PAGE",
                    "app_id": "999",
                    "expires_at": 0,
                    "scopes": ["pages_manage_posts"],
                }
            },
        )
        client = fg.FacebookGraphClient("102345678901234", "EAAB_SECRET_TOKEN", session=session)
        debug = client.debug_token("app1", "secret1")
        self.assertTrue(debug["is_valid"])
        self.assertIsNone(debug["days_until_expiry"])
        self.assertEqual(debug["missing_permissions"], ["pages_read_engagement"])

    def test_publish_photo_success_and_error_classification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            png = _create_png(Path(tmp) / "card.png")
            session = MagicMock(spec=requests.Session)
            session.post.return_value = _make_response(
                200,
                {"id": "987654321", "post_id": "102345678901234_987654321"},
            )
            client = fg.FacebookGraphClient("102345678901234", "EAAB_SECRET_TOKEN", session=session)
            result = client.publish_photo(png, "Hello Facebook!")
            self.assertEqual(result["photo_id"], "987654321")
            self.assertEqual(result["external_id"], "102345678901234_987654321")
            self.assertEqual(
                result["permalink"],
                "https://www.facebook.com/102345678901234/posts/987654321",
            )

            # 400 validation error -> definite non-publish
            session.post.return_value = _make_response(
                400,
                {"error": {"message": "Permissions error", "code": 200}},
            )
            with self.assertRaises(fg.FacebookGraphError) as err_400:
                client.publish_photo(png, "Hello Facebook!")
            self.assertTrue(err_400.exception.is_definite_non_publish)

            # 500 server error -> ambiguous / transient
            session.post.return_value = _make_response(
                500,
                {"error": {"message": "Internal error", "code": 2}},
            )
            with self.assertRaises(fg.FacebookGraphError) as err_500:
                client.publish_photo(png, "Hello Facebook!")
            self.assertFalse(err_500.exception.is_definite_non_publish)
            self.assertTrue(err_500.exception.is_transient)

            # Network timeout -> ambiguous / not definite non-publish
            session.post.side_effect = requests.Timeout("timed out")
            with self.assertRaises(fg.FacebookGraphError) as err_net:
                client.publish_photo(png, "Hello Facebook!")
            self.assertFalse(err_net.exception.is_definite_non_publish)
            self.assertTrue(err_net.exception.is_transient)

    def test_api_access_blocked_subcode_adds_hint(self) -> None:
        session = MagicMock(spec=requests.Session)
        session.get.return_value = _make_response(
            400,
            {"error": {"message": "API access blocked.", "type": "OAuthException", "code": 200, "error_subcode": 5258005}},
        )
        client = fg.FacebookGraphClient("102345678901234", "EAAB_SECRET_TOKEN", session=session)
        with self.assertRaises(fg.FacebookGraphError) as ctx:
            client.verify_page_access()
        self.assertEqual(ctx.exception.error_subcode, 5258005)
        self.assertIn("Account Quality", str(ctx.exception))
        self.assertTrue(ctx.exception.is_definite_non_publish)

    def test_publish_photo_rejects_corrupt_or_oversized_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.png"
            bad.write_bytes(b"not an image")
            client = fg.FacebookGraphClient("102345678901234", "EAAB_SECRET_TOKEN")
            with self.assertRaises(fg.FacebookGraphError) as ctx:
                client.publish_photo(bad, "Caption")
            self.assertTrue(ctx.exception.is_definite_non_publish)

    def test_publish_multi_photo_uploads_slides_and_posts_feed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            slides = [_create_png(Path(tmp) / f"slide_0{i}.png") for i in range(1, 5)]
            session = MagicMock(spec=requests.Session)
            session.post.side_effect = [
                _make_response(200, {"id": "101"}),
                _make_response(200, {"id": "102"}),
                _make_response(200, {"id": "103"}),
                _make_response(200, {"id": "104"}),
                _make_response(200, {"id": "102345678901234_555666"}),
            ]
            client = fg.FacebookGraphClient("102345678901234", "EAAB_SECRET_TOKEN", session=session)
            result = client.publish_multi_photo(slides, "4-slide carousel caption")

            self.assertEqual(session.post.call_count, 5)
            self.assertEqual(result["photo_ids"], ["101", "102", "103", "104"])
            self.assertEqual(result["external_id"], "102345678901234_555666")
            self.assertEqual(
                result["permalink"],
                "https://www.facebook.com/102345678901234/posts/555666",
            )
            feed_call = session.post.call_args_list[-1]
            self.assertIn("/feed", feed_call.args[0])
            self.assertEqual(feed_call.kwargs["data"]["attached_media[0]"], '{"media_fbid": "101"}')
            self.assertEqual(feed_call.kwargs["data"]["attached_media[3]"], '{"media_fbid": "104"}')

            # Upfront validation rejects missing/corrupt slide before any HTTP call
            session.reset_mock()
            bad_slides = slides[:3] + [Path(tmp) / "missing.png"]
            with self.assertRaises(fg.FacebookGraphError) as err:
                client.publish_multi_photo(bad_slides, "Caption")
            self.assertTrue(err.exception.is_definite_non_publish)
            self.assertEqual(session.post.call_count, 0)
