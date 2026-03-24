from __future__ import annotations

import os
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from visual_lookup import (
    _build_cache_key,
    _VisualLookupError,
    encode_image_to_base64,
    run_visual_lookup,
    search_bing_visual,
    search_google_lens,
)


class VisualLookupTests(unittest.TestCase):
    def test_encode_image_to_base64_prefixes_data_uri(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".jpg") as handle:
            handle.write(b"fixture")
            handle.flush()
            encoded = encode_image_to_base64(handle.name)
        self.assertTrue(encoded.startswith("data:image/jpeg;base64,"))

    def test_google_lens_missing_key_is_safe(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".jpg") as handle:
            handle.write(b"fixture")
            handle.flush()
            with patch.dict(os.environ, {}, clear=True):
                result = search_google_lens(handle.name)
        self.assertEqual(result["source"], "google_lens")
        self.assertEqual(result["reason"], "missing_serpapi_key")
        self.assertEqual(result["matches"], [])

    def test_bing_visual_missing_key_is_safe(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".jpg") as handle:
            handle.write(b"fixture")
            handle.flush()
            with patch.dict(os.environ, {}, clear=True):
                result = search_bing_visual(handle.name)
        self.assertEqual(result["source"], "bing_visual")
        self.assertEqual(result["reason"], "missing_bing_visual_key")
        self.assertEqual(result["matches"], [])

    def test_run_visual_lookup_falls_back_without_crashing(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".jpg") as handle:
            handle.write(b"fixture")
            handle.flush()
            with patch.dict(os.environ, {}, clear=True):
                result = run_visual_lookup(handle.name)
        self.assertIn(result["source"], {"google_lens", "bing_visual"})
        self.assertEqual(result["confidence"], 0.0)
        self.assertEqual(result["validation"], "fail")
        self.assertEqual(result["matches"], [])

    def test_google_lens_timeout_is_safe(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".jpg") as handle:
            handle.write(b"fixture")
            handle.flush()
            with patch.dict(os.environ, {"SERPAPI_API_KEY": "fixture"}, clear=True):
                with patch(
                    "visual_lookup._request_json", side_effect=_VisualLookupError("timeout")
                ):
                    result = search_google_lens(handle.name)
        self.assertEqual(result["reason"], "timeout")
        self.assertEqual(result["matches"], [])

    def test_cache_key_uses_image_content(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".jpg") as handle:
            handle.write(b"fixture")
            handle.flush()
            key = _build_cache_key("google_lens", handle.name)
        self.assertEqual(key, f"google_lens_{sha256(b'fixture').hexdigest()}")

    def test_google_lens_uses_cache_before_request(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".jpg") as handle:
            handle.write(b"fixture")
            handle.flush()
            with (
                patch.dict(os.environ, {"SERPAPI_API_KEY": "fixture"}, clear=True),
                patch(
                    "visual_lookup._read_cached_result",
                    return_value={
                        "source": "google_lens",
                        "matches": [],
                        "reason": "cached",
                        "cache_hit": True,
                    },
                ),
                patch("visual_lookup._request_json") as request_mock,
            ):
                result = search_google_lens(handle.name)
        self.assertEqual(result["reason"], "cached")
        self.assertTrue(result["cache_hit"])
        request_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
