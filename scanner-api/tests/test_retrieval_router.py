from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lookup_engine import build_price_result
from retrieval_router import infer_retailer_source, retrieve_candidates


class RetrievalRouterTests(unittest.TestCase):
    def test_strong_ocr_crop_uses_text_and_retailer_route(self) -> None:
        with (
            patch.dict(
                os.environ,
                {
                    "ENABLE_EXTERNAL_VISUAL_LOOKUP": "0",
                    "ENABLE_TEXT_RETAILER_SEARCH": "1",
                    "ENABLE_BARCODE_LOOKUP": "1",
                },
                clear=False,
            ),
            patch(
                "retrieval_router._run_text_lookup",
                AsyncMock(
                    return_value=[
                        build_price_result(
                            source_type="lookup",
                            source="local_catalog",
                            product_name="Acme Humidifier H100",
                            match_type="catalog_text_match",
                            confidence=0.74,
                        )
                    ]
                ),
            ) as text_mock,
            patch(
                "retrieval_router.enrich_retailer_matches",
                AsyncMock(return_value={"price_results": [], "eligible": True, "attempted": True}),
            ) as retailer_mock,
        ):
            result = asyncio.run(
                retrieve_candidates(
                    b"fixture",
                    {
                        "crop_index": 0,
                        "crop_count": 1,
                        "crop_type": "package_front_visual",
                        "quality_score": 0.8,
                        "search_limit": 1,
                    },
                    {
                        "brand": "Acme",
                        "model": "H100",
                        "ocr_confidence": 0.88,
                        "ocr_text": "Acme Humidifier H100",
                        "ocr_text_raw": "Acme Humidifier H100",
                    },
                    {"value": None, "source": None},
                )
            )

        self.assertEqual(result["strategy_order"][:2], ["text_lookup", "retailer_search"])
        self.assertTrue(text_mock.await_count >= 1)
        self.assertTrue(retailer_mock.await_count >= 1)

    def test_amazon_likely_crop_runs_visual_without_weak_signal_gate(self) -> None:
        with (
            patch.dict(
                os.environ,
                {"ENABLE_EXTERNAL_VISUAL_LOOKUP": "1", "PRIMARY_VISUAL_PROVIDER": "serpapi"},
                clear=False,
            ),
            patch("retrieval_router._run_text_lookup", AsyncMock(return_value=[])),
            patch(
                "retrieval_router.enrich_retailer_matches",
                AsyncMock(return_value={"price_results": [], "eligible": True, "attempted": True}),
            ),
            patch(
                "retrieval_router.run_visual_lookup",
                return_value={
                    "source": "google_lens",
                    "matches": [{"title": "Amazon Echo Dot", "rank_score": 0.85}],
                    "top_match": "Amazon Echo Dot",
                    "confidence": 0.85,
                    "rank_score": 0.85,
                    "reason": "ok",
                },
            ),
        ):
            result = asyncio.run(
                retrieve_candidates(
                    b"fixture",
                    {
                        "crop_index": 0,
                        "crop_count": 1,
                        "crop_type": "package_front_visual",
                        "quality_score": 0.85,
                        "search_limit": 1,
                    },
                    {
                        "brand": "Amazon",
                        "model": "Echo",
                        "ocr_confidence": 0.92,
                        "ocr_text": "Amazon Echo Dot",
                        "ocr_text_raw": "Amazon Echo Dot",
                    },
                    {"value": None, "source": None},
                )
            )

        self.assertIn("external_visual_lookup", result["strategy_order"])
        self.assertEqual(result["visual_lookup"]["source"], "google_lens")
        self.assertEqual(result["status"], "ok")

    def test_costco_likely_crop_prefers_text_item_number_route(self) -> None:
        inference = infer_retailer_source(
            {},
            {
                "brand": "Kirkland",
                "model": None,
                "ocr_text": "Kirkland Signature Item # 12345",
                "ocr_text_raw": "Kirkland Signature Item # 12345",
            },
            {"value": None, "source": None},
        )

        self.assertGreaterEqual(inference["costco_score"], 0.8)

        with patch.dict(os.environ, {"ENABLE_EXTERNAL_VISUAL_LOOKUP": "0"}, clear=False):
            with (
                patch("retrieval_router._run_text_lookup", AsyncMock(return_value=[])),
                patch(
                    "retrieval_router.enrich_retailer_matches",
                    AsyncMock(return_value={"price_results": [], "eligible": True, "attempted": True}),
                ),
            ):
                result = asyncio.run(
                    retrieve_candidates(
                        b"fixture",
                        {
                            "crop_index": 0,
                            "crop_count": 1,
                            "crop_type": "package_front_visual",
                            "quality_score": 0.8,
                            "search_limit": 1,
                        },
                        {
                            "brand": "Kirkland",
                            "model": None,
                            "ocr_confidence": 0.8,
                            "ocr_text": "Kirkland Signature Item # 12345",
                            "ocr_text_raw": "Kirkland Signature Item # 12345",
                        },
                        {"value": None, "source": None},
                    )
                )

        self.assertEqual(result["strategy_order"][0], "text_lookup")
        self.assertEqual(result["strategy_order"][1], "retailer_search")

    def test_walmart_marketplace_likely_crop_prefers_supporting_route(self) -> None:
        with patch.dict(os.environ, {"ENABLE_EXTERNAL_VISUAL_LOOKUP": "0"}, clear=False):
            with (
                patch("retrieval_router._run_text_lookup", AsyncMock(return_value=[])),
                patch(
                    "retrieval_router.enrich_retailer_matches",
                    AsyncMock(return_value={"price_results": [], "eligible": True, "attempted": True}),
                ),
            ):
                result = asyncio.run(
                    retrieve_candidates(
                        b"fixture",
                        {
                            "crop_index": 0,
                            "crop_count": 1,
                            "crop_type": "package_front_visual",
                            "quality_score": 0.8,
                            "search_limit": 1,
                        },
                        {
                            "brand": "Acme",
                            "model": "H100",
                            "ocr_confidence": 0.7,
                            "ocr_text": "Distributed by Walmart seller Acme H100",
                            "ocr_text_raw": "Distributed by Walmart seller Acme H100",
                        },
                        {"value": None, "source": None},
                    )
                )

        self.assertIn("retailer_search", result["strategy_order"])
        self.assertGreaterEqual(
            result["retailer_inference"]["walmart_marketplace_score"],
            0.7,
        )

    def test_missing_provider_key_returns_structured_provider_unavailable(self) -> None:
        with patch.dict(
            os.environ,
            {
                "ENABLE_EXTERNAL_VISUAL_LOOKUP": "1",
                "PRIMARY_VISUAL_PROVIDER": "serpapi",
                "SERPAPI_API_KEY": "",
                "BING_VISUAL_KEY": "",
            },
            clear=False,
        ):
            result = asyncio.run(
                retrieve_candidates(
                    b"fixture",
                    {
                        "crop_index": 0,
                        "crop_count": 1,
                        "crop_type": "package_front_visual",
                        "quality_score": 0.8,
                        "search_limit": 1,
                    },
                    {
                        "brand": "Amazon",
                        "model": "Echo",
                        "ocr_confidence": 0.9,
                        "ocr_text": "Amazon Echo Dot",
                        "ocr_text_raw": "Amazon Echo Dot",
                    },
                    {"value": None, "source": None},
                )
            )

        self.assertEqual(result["errors"][0]["code"], "provider_unavailable")


if __name__ == "__main__":
    unittest.main()
