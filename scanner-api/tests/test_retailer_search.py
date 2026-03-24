from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from amazon_provider import AmazonProvider, _normalize_amazon_item
from marketplace_providers import ProviderMalformedResponseError, ProviderTimeoutError
from marketplace_types import NormalizedProduct
from retailer_search import build_query_plan, enrich_retailer_matches
from walmart_provider import WalmartProvider, _normalize_walmart_item


class _FakeProvider:
    def __init__(
        self,
        *,
        configured: bool = True,
        results: list[NormalizedProduct] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.provider_name = "fake"
        self._configured = configured
        self._results = results or []
        self._error = error
        self.calls = 0

    def is_configured(self) -> bool:
        return self._configured

    def search_product(
        self,
        query: str,
        *,
        brand: str | None = None,
        upc: str | None = None,
        model: str | None = None,
    ) -> list[NormalizedProduct]:
        self.calls += 1
        if self._error is not None:
            raise self._error
        return list(self._results)

    def get_product_details(self, product_id: str) -> NormalizedProduct | None:
        return None


class RetailerSearchTests(unittest.TestCase):
    def test_query_plan_prefers_upc_then_model_then_text(self) -> None:
        plan = build_query_plan(
            {
                "upc": "012345678901",
                "brand": "Acme",
                "model": "H100",
                "ocr_text": "Acme Humidifier Filter Pack",
            },
            crop_index=0,
            crop_count=1,
            best_candidate={"product_name": "Acme Humidifier"},
            visual_lookup_result={"top_match": "Acme replacement filter"},
        )

        self.assertEqual(plan[0], "012345678901")
        self.assertIn("Acme H100", plan)
        self.assertIn("H100", plan)
        self.assertIn("Acme Humidifier", plan)

    def test_query_plan_appends_item_suffix_for_multi_crop_without_upc(self) -> None:
        plan = build_query_plan(
            {
                "upc": None,
                "brand": "Acme",
                "model": "H100",
                "ocr_text": "Acme Humidifier Filter Pack",
            },
            crop_index=1,
            crop_count=3,
        )

        self.assertTrue(plan)
        self.assertTrue(all(query.endswith("item 2") for query in plan))

    def test_amazon_provider_is_disabled_without_credentials(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            self.assertFalse(AmazonProvider().is_configured())

    def test_amazon_provider_stays_disabled_without_enable_flag(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "AMAZON_ACCESS_KEY": "key",
                "AMAZON_SECRET_KEY": "secret",
                "AMAZON_PARTNER_TAG": "tag",
            },
            clear=True,
        ):
            self.assertFalse(AmazonProvider().is_configured())

    def test_walmart_provider_is_disabled_without_credentials(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            self.assertFalse(WalmartProvider().is_configured())

    def test_walmart_provider_stays_disabled_without_enable_flag(self) -> None:
        with patch.dict("os.environ", {"WALMART_API_KEY": "token"}, clear=True):
            self.assertFalse(WalmartProvider().is_configured())

    def test_amazon_normalization_returns_common_schema(self) -> None:
        product = _normalize_amazon_item(
            {
                "ASIN": "B001",
                "DetailPageURL": "https://amazon.example/item",
                "ItemInfo": {
                    "Title": {"DisplayValue": "Acme Humidifier"},
                    "ByLineInfo": {"Brand": {"DisplayValue": "Acme"}},
                    "ManufactureInfo": {"Model": "H100"},
                },
                "Images": {"Primary": {"Large": {"URL": "https://img.example/a.jpg"}}},
                "OffersV2": {
                    "Listings": [
                        {
                            "Price": {"Amount": 49.99, "Currency": "USD"},
                            "Availability": {"Message": "In Stock"},
                        }
                    ]
                },
            },
            query="Acme Humidifier",
        )
        self.assertEqual(product.provider, "amazon")
        self.assertEqual(product.provider_product_id, "B001")
        self.assertEqual(product.title, "Acme Humidifier")
        self.assertEqual(product.brand, "Acme")
        self.assertEqual(product.model, "H100")

    def test_walmart_normalization_returns_common_schema(self) -> None:
        product = _normalize_walmart_item(
            {
                "itemId": "123",
                "productName": "Acme Humidifier",
                "brand": "Acme",
                "price": {"amount": 39.99, "currency": "USD"},
                "images": [{"url": "https://img.example/w.jpg"}],
                "productUrl": "https://walmart.example/item",
                "averageRating": 4.4,
                "numberOfReviews": 16,
                "availabilityStatus": "IN_STOCK",
                "upc": "012345678901",
                "modelNumber": "H100",
            },
            query="Acme Humidifier",
        )
        self.assertEqual(product.provider, "walmart")
        self.assertEqual(product.provider_product_id, "123")
        self.assertEqual(product.currency, "USD")
        self.assertEqual(product.review_count, 16)

    def test_below_threshold_skips_all_providers(self) -> None:
        result = asyncio.run(
            enrich_retailer_matches(
                {"ocr_confidence": 0.1, "ocr_text": "", "brand": None, "model": None, "upc": None},
                crop_index=0,
                crop_count=1,
                best_candidate={"confidence": 0.1, "product_name": None},
                visual_lookup_result=None,
            )
        )
        self.assertEqual(result["providers_checked"], [])
        self.assertFalse(result["lookup_path"])
        self.assertFalse(result["attempted"])
        self.assertEqual(result["skipped_reason"], "below_threshold")

    def test_cache_behavior_avoids_duplicate_live_call(self) -> None:
        provider = _FakeProvider(
            results=[
                NormalizedProduct(
                    provider="amazon",
                    provider_product_id="A1",
                    title="Acme Humidifier",
                    confidence=0.8,
                )
            ]
        )
        memory_cache: dict[str, dict[str, object]] = {}

        def fake_load(
            provider_name: str,
            lookup_type: str,
            *,
            upc: str | None,
            query: str | None,
            model: str | None,
        ):
            return memory_cache.get(provider_name)

        def fake_store(
            provider_name: str,
            lookup_type: str,
            *,
            upc: str | None,
            query: str | None,
            model: str | None,
            payload: dict[str, object],
        ) -> None:
            memory_cache[provider_name] = payload

        with (
            patch("retailer_search._provider_order", return_value=("amazon",)),
            patch("retailer_search._build_provider", return_value=provider),
            patch("retailer_search.load_cache", side_effect=fake_load),
            patch("retailer_search.store_cache", side_effect=fake_store),
        ):
            first = asyncio.run(
                enrich_retailer_matches(
                    {
                        "ocr_confidence": 0.8,
                        "ocr_text": "Acme Humidifier",
                        "brand": "Acme",
                        "model": None,
                        "upc": None,
                    },
                    crop_index=0,
                    crop_count=1,
                )
            )
            second = asyncio.run(
                enrich_retailer_matches(
                    {
                        "ocr_confidence": 0.8,
                        "ocr_text": "Acme Humidifier",
                        "brand": "Acme",
                        "model": None,
                        "upc": None,
                    },
                    crop_index=0,
                    crop_count=1,
                )
            )
        self.assertEqual(provider.calls, 1)
        self.assertFalse(first["cache_hit"])
        self.assertTrue(second["cache_hit"])
        self.assertTrue(first["attempted"])
        self.assertEqual(first["query"], "Acme Humidifier")
        self.assertEqual(first["raw_provider_summaries"][0]["queries_tried"], ["Acme Humidifier"])

    def test_provider_timeout_is_non_fatal(self) -> None:
        provider = _FakeProvider(error=ProviderTimeoutError("timeout"))
        with (
            patch("retailer_search._provider_order", return_value=("amazon",)),
            patch("retailer_search._build_provider", return_value=provider),
            patch("retailer_search.load_cache", return_value=None),
            patch("retailer_search.store_cache"),
        ):
            result = asyncio.run(
                enrich_retailer_matches(
                    {
                        "ocr_confidence": 0.8,
                        "ocr_text": "Acme",
                        "brand": "Acme",
                        "model": None,
                        "upc": None,
                    },
                    crop_index=0,
                    crop_count=1,
                )
            )
        self.assertEqual(result["raw_provider_summaries"][0]["reason"], "timeout")
        self.assertEqual(result["raw_provider_summaries"][0]["queries_tried"], ["Acme"])

    def test_provider_malformed_response_is_non_fatal(self) -> None:
        provider = _FakeProvider(error=ProviderMalformedResponseError("bad_payload"))
        with (
            patch("retailer_search._provider_order", return_value=("amazon",)),
            patch("retailer_search._build_provider", return_value=provider),
            patch("retailer_search.load_cache", return_value=None),
            patch("retailer_search.store_cache"),
        ):
            result = asyncio.run(
                enrich_retailer_matches(
                    {
                        "ocr_confidence": 0.8,
                        "ocr_text": "Acme",
                        "brand": "Acme",
                        "model": None,
                        "upc": None,
                    },
                    crop_index=0,
                    crop_count=1,
                )
            )
        self.assertEqual(result["raw_provider_summaries"][0]["reason"], "bad_payload")
        self.assertEqual(result["raw_provider_summaries"][0]["queries_tried"], ["Acme"])

    def test_duplicate_matches_are_deduped(self) -> None:
        product = NormalizedProduct(
            provider="amazon", provider_product_id="A1", title="Acme Humidifier", confidence=0.8
        )
        provider = _FakeProvider(results=[product, product])
        with (
            patch("retailer_search._provider_order", return_value=("amazon",)),
            patch("retailer_search._build_provider", return_value=provider),
        ):
            result = asyncio.run(
                enrich_retailer_matches(
                    {
                        "ocr_confidence": 0.8,
                        "ocr_text": "Acme",
                        "brand": "Acme",
                        "model": None,
                        "upc": None,
                    },
                    crop_index=0,
                    crop_count=1,
                )
            )
        self.assertEqual(len(result["price_results"]), 1)
        self.assertTrue(result["attempted"])


if __name__ == "__main__":
    unittest.main()
