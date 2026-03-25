from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lookup_engine import build_price_result
from retrieval_router import (
    _compute_confidence_band,
    _extract_router_evidence,
    _is_exact_barcode_resolution,
    _score_candidates,
    _select_router_candidate,
    apply_judge_selection_decision,
    infer_retailer_source,
    retrieve_candidates,
    validate_selection_decision,
)


class RetrievalRouterTests(unittest.TestCase):
    def _base_crop_metadata(self) -> dict[str, object]:
        return {
            "crop_index": 0,
            "crop_count": 1,
            "crop_type": "package_front_visual",
            "quality_score": 0.8,
            "search_limit": 1,
        }

    def _base_identifiers(self) -> dict[str, object]:
        return {
            "brand": "Acme",
            "model": "H100",
            "extracted_brand": "Acme",
            "extracted_model": "H100",
            "ocr_confidence": 0.88,
            "ocr_text": "Acme Humidifier H100 32oz",
            "ocr_text_raw": "Acme Humidifier H100 32oz",
        }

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

    def test_top_candidate_includes_why_this_won_and_debug_trace(self) -> None:
        with (
            patch.dict(
                os.environ,
                {
                    "RETRIEVAL_ROUTER_DEBUG": "1",
                    "ENABLE_EXTERNAL_VISUAL_LOOKUP": "0",
                    "ENABLE_TEXT_RETAILER_SEARCH": "1",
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
                            product_name="Acme Humidifier H100 32oz",
                            price=49.99,
                            match_type="catalog_text_match",
                            confidence=0.7,
                        ),
                        build_price_result(
                            source_type="marketplace_enrichment",
                            source="amazon",
                            product_name="Replacement Bundle",
                            price=0.0,
                            match_type="marketplace_api",
                            confidence=0.76,
                        ),
                    ]
                ),
            ),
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
                        "ocr_confidence": 0.88,
                        "ocr_text": "Acme Humidifier H100 32oz",
                        "ocr_text_raw": "Acme Humidifier H100 32oz",
                    },
                    {"value": None, "source": None},
                )
            )

        self.assertIn("why_this_won", result["top_candidate"])
        self.assertIsNotNone(result["debug_trace"])
        self.assertIn("query_strings_used", result["debug_trace"])
        self.assertEqual(result["top_candidate"]["title"], "Acme Humidifier H100 32oz")
        self.assertEqual(result["selection_decision"]["decision"], "select_candidate")
        self.assertEqual(result["selection_decision"]["selected_candidate_index"], 0)
        self.assertEqual(result["selection_decision"]["confidence_band"], result["confidence_band"])
        self.assertIsInstance(result["selection_decision"]["reasoning"], list)
        self.assertIn("corrected_fields", result["selection_decision"])

    def test_conflicting_near_tied_results_degrade_to_unresolved(self) -> None:
        with (
            patch.dict(
                os.environ,
                {"ENABLE_EXTERNAL_VISUAL_LOOKUP": "0", "ENABLE_TEXT_RETAILER_SEARCH": "1"},
                clear=False,
            ),
            patch(
                "retrieval_router._run_text_lookup",
                AsyncMock(
                    return_value=[
                        build_price_result(
                            source_type="lookup",
                            source="local_catalog",
                            product_name="Acme H100 Filter",
                            price=24.99,
                            match_type="catalog_text_match",
                            confidence=0.54,
                        ),
                        build_price_result(
                            source_type="marketplace_enrichment",
                            source="amazon",
                            product_name="Bravo XR200 Filter",
                            price=25.99,
                            match_type="marketplace_api",
                            confidence=0.53,
                        ),
                    ]
                ),
            ),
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
                        "brand": None,
                        "model": None,
                        "ocr_confidence": 0.55,
                        "ocr_text": "mystery carton label",
                        "ocr_text_raw": "mystery carton label",
                    },
                    {"value": None, "source": None},
                )
            )

        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["confidence_band"], "unresolved")
        self.assertTrue(result["conflict_flags"]["near_tied_identities"])
        self.assertEqual(result["selection_decision"]["decision"], "unresolved")
        self.assertIsNone(result["selection_decision"]["selected_candidate_index"])
        self.assertEqual(result["selection_decision"]["confidence_band"], "unresolved")

    def test_grouped_candidates_select_representative_price(self) -> None:
        with (
            patch.dict(
                os.environ,
                {"ENABLE_EXTERNAL_VISUAL_LOOKUP": "0", "ENABLE_TEXT_RETAILER_SEARCH": "1"},
                clear=False,
            ),
            patch(
                "retrieval_router._run_text_lookup",
                AsyncMock(
                    return_value=[
                        build_price_result(
                            source_type="marketplace_enrichment",
                            source="amazon",
                            product_name="Acme Humidifier H100",
                            price=29.99,
                            match_type="marketplace_api",
                            confidence=0.7,
                        ),
                        build_price_result(
                            source_type="marketplace_enrichment",
                            source="walmart",
                            product_name="Acme Humidifier H100 Bundle",
                            price=89.99,
                            match_type="marketplace_api",
                            confidence=0.69,
                        ),
                    ]
                ),
            ),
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
                        "ocr_confidence": 0.9,
                        "ocr_text": "Acme H100 humidifier 32oz",
                        "ocr_text_raw": "Acme H100 humidifier 32oz",
                    },
                    {"value": None, "source": None},
                )
            )

        self.assertEqual(result["top_candidate"]["representative_price"], 29.99)
        self.assertEqual(result["top_candidate"]["price_range"], [29.99, 89.99])
        self.assertIn("priced result", result["top_candidate"]["why_this_won"])

    def test_validator_accepts_valid_select_candidate_contract(self) -> None:
        is_valid, error_code = validate_selection_decision(
            {
                "decision": "select_candidate",
                "selected_candidate_index": 0,
                "confidence_band": "high",
                "reasoning": ["brand matched"],
                "corrected_fields": {
                    "brand": "Acme",
                    "model": "H100",
                    "product_type": None,
                },
            },
            candidates=[{"title": "Acme Humidifier H100"}],
        )

        self.assertTrue(is_valid)
        self.assertIsNone(error_code)

    def test_validator_accepts_valid_unresolved_contract(self) -> None:
        is_valid, error_code = validate_selection_decision(
            {
                "decision": "unresolved",
                "selected_candidate_index": None,
                "confidence_band": "unresolved",
                "reasoning": ["evidence conflicted"],
                "corrected_fields": {
                    "brand": None,
                    "model": None,
                    "product_type": None,
                },
            },
            candidates=[{"title": "Acme Humidifier H100"}],
        )

        self.assertTrue(is_valid)
        self.assertIsNone(error_code)

    def test_validator_rejects_unresolved_with_non_null_index(self) -> None:
        is_valid, error_code = validate_selection_decision(
            {
                "decision": "unresolved",
                "selected_candidate_index": 0,
                "confidence_band": "unresolved",
                "reasoning": ["conflict"],
                "corrected_fields": {
                    "brand": None,
                    "model": None,
                    "product_type": None,
                },
            },
            candidates=[{"title": "Acme Humidifier H100"}],
        )

        self.assertFalse(is_valid)
        self.assertEqual(error_code, "unresolved_requires_null_index")

    def test_validator_rejects_select_candidate_with_null_index(self) -> None:
        is_valid, error_code = validate_selection_decision(
            {
                "decision": "select_candidate",
                "selected_candidate_index": None,
                "confidence_band": "medium",
                "reasoning": ["brand matched"],
                "corrected_fields": {
                    "brand": "Acme",
                    "model": "H100",
                    "product_type": None,
                },
            },
            candidates=[{"title": "Acme Humidifier H100"}],
        )

        self.assertFalse(is_valid)
        self.assertEqual(error_code, "select_candidate_requires_int_index")

    def test_validator_rejects_unresolved_with_non_unresolved_confidence(self) -> None:
        is_valid, error_code = validate_selection_decision(
            {
                "decision": "unresolved",
                "selected_candidate_index": None,
                "confidence_band": "low",
                "reasoning": ["weak evidence"],
                "corrected_fields": {
                    "brand": None,
                    "model": None,
                    "product_type": None,
                },
            },
            candidates=[{"title": "Acme Humidifier H100"}],
        )

        self.assertFalse(is_valid)
        self.assertEqual(error_code, "unresolved_requires_unresolved_confidence")

    def test_validator_rejects_out_of_range_selected_candidate_index(self) -> None:
        is_valid, error_code = validate_selection_decision(
            {
                "decision": "select_candidate",
                "selected_candidate_index": 3,
                "confidence_band": "high",
                "reasoning": ["brand matched"],
                "corrected_fields": {
                    "brand": "Acme",
                    "model": "H100",
                    "product_type": None,
                },
            },
            candidates=[{"title": "Acme Humidifier H100"}],
        )

        self.assertFalse(is_valid)
        self.assertEqual(error_code, "selected_candidate_index_out_of_range")

    def test_validator_rejects_malformed_corrected_fields(self) -> None:
        is_valid, error_code = validate_selection_decision(
            {
                "decision": "select_candidate",
                "selected_candidate_index": 0,
                "confidence_band": "high",
                "reasoning": ["brand matched"],
                "corrected_fields": {"brand": "Acme"},
            },
            candidates=[{"title": "Acme Humidifier H100"}],
        )

        self.assertFalse(is_valid)
        self.assertEqual(error_code, "invalid_corrected_fields_keys")

    def test_validator_rejects_invalid_decision(self) -> None:
        is_valid, error_code = validate_selection_decision(
            {
                "decision": "pick_it",
                "selected_candidate_index": 0,
                "confidence_band": "high",
                "reasoning": ["brand matched"],
                "corrected_fields": {
                    "brand": "Acme",
                    "model": "H100",
                    "product_type": None,
                },
            },
            candidates=[{"title": "Acme Humidifier H100"}],
        )

        self.assertFalse(is_valid)
        self.assertEqual(error_code, "invalid_decision")

    def test_invalid_judge_output_falls_back_to_router_decision(self) -> None:
        with (
            patch.dict(
                os.environ,
                {
                    "RETRIEVAL_ROUTER_DEBUG": "1",
                    "ENABLE_EXTERNAL_VISUAL_LOOKUP": "0",
                    "ENABLE_TEXT_RETAILER_SEARCH": "1",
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
                            product_name="Acme Humidifier H100 32oz",
                            price=49.99,
                            match_type="catalog_text_match",
                            confidence=0.7,
                        ),
                    ]
                ),
            ),
            patch(
                "retrieval_router.enrich_retailer_matches",
                AsyncMock(return_value={"price_results": [], "eligible": True, "attempted": True}),
            ),
        ):
            result = asyncio.run(
                retrieve_candidates(
                    b"fixture",
                    self._base_crop_metadata(),
                    self._base_identifiers(),
                    {"value": None, "source": None},
                    judge_output={
                        "decision": "unresolved",
                        "selected_candidate_index": 0,
                        "confidence_band": "unresolved",
                        "reasoning": ["bad index contract"],
                        "corrected_fields": {
                            "brand": None,
                            "model": None,
                            "product_type": None,
                        },
                    },
                )
            )

        self.assertEqual(result["selection_decision"]["decision"], "select_candidate")
        self.assertEqual(result["selection_decision"]["selected_candidate_index"], 0)
        self.assertEqual(
            result["debug_trace"]["judge_merge"]["reason"],
            "invalid_output",
        )
        self.assertEqual(
            result["debug_trace"]["judge_merge"]["validation_error"],
            "unresolved_requires_null_index",
        )

    def test_valid_judge_output_is_applied_safely(self) -> None:
        with (
            patch.dict(
                os.environ,
                {
                    "RETRIEVAL_ROUTER_DEBUG": "1",
                    "ENABLE_EXTERNAL_VISUAL_LOOKUP": "0",
                    "ENABLE_TEXT_RETAILER_SEARCH": "1",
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
                            product_name="Acme Humidifier H100 32oz",
                            price=49.99,
                            match_type="catalog_text_match",
                            confidence=0.7,
                        ),
                    ]
                ),
            ),
            patch(
                "retrieval_router.enrich_retailer_matches",
                AsyncMock(return_value={"price_results": [], "eligible": True, "attempted": True}),
            ),
        ):
            result = asyncio.run(
                retrieve_candidates(
                    b"fixture",
                    self._base_crop_metadata(),
                    self._base_identifiers(),
                    {"value": None, "source": None},
                    judge_output={
                        "decision": "select_candidate",
                        "selected_candidate_index": 0,
                        "confidence_band": "medium",
                        "reasoning": ["judge corroborated model match"],
                        "corrected_fields": {
                            "brand": "Acme",
                            "model": "ZX9",
                            "product_type": "humidifier",
                        },
                    },
                )
            )

        self.assertEqual(result["selection_decision"]["decision"], "select_candidate")
        self.assertEqual(result["selection_decision"]["confidence_band"], "medium")
        self.assertEqual(result["selection_decision"]["reasoning"], ["judge corroborated model match"])
        self.assertEqual(result["selection_decision"]["corrected_fields"]["brand"], "Acme")
        self.assertEqual(result["selection_decision"]["corrected_fields"]["model"], "H100")
        self.assertEqual(result["selection_decision"]["corrected_fields"]["product_type"], "humidifier")
        self.assertTrue(result["debug_trace"]["judge_merge"]["judge_applied"])
        self.assertEqual(result["debug_trace"]["judge_merge"]["reason"], "merged")

    def test_no_judge_path_still_emits_full_decision_object(self) -> None:
        with (
            patch.dict(
                os.environ,
                {
                    "ENABLE_EXTERNAL_VISUAL_LOOKUP": "0",
                    "ENABLE_TEXT_RETAILER_SEARCH": "1",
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
                            product_name="Acme Humidifier H100 32oz",
                            price=49.99,
                            match_type="catalog_text_match",
                            confidence=0.7,
                        ),
                    ]
                ),
            ),
            patch(
                "retrieval_router.enrich_retailer_matches",
                AsyncMock(return_value={"price_results": [], "eligible": True, "attempted": True}),
            ),
        ):
            result = asyncio.run(
                retrieve_candidates(
                    b"fixture",
                    self._base_crop_metadata(),
                    self._base_identifiers(),
                    {"value": None, "source": None},
                )
            )

        decision = result["selection_decision"]
        self.assertEqual(
            set(decision.keys()),
            {"decision", "selected_candidate_index", "confidence_band", "reasoning", "corrected_fields"},
        )
        self.assertEqual(
            set(decision["corrected_fields"].keys()),
            {"brand", "model", "product_type"},
        )

    def test_apply_judge_selection_decision_emits_skip_debug_when_debug_enabled(self) -> None:
        router_result = {
            "selection_decision": {
                "decision": "select_candidate",
                "selected_candidate_index": 0,
                "confidence_band": "medium",
                "reasoning": ["router matched title"],
                "corrected_fields": {
                    "brand": "Acme",
                    "model": "H100",
                    "product_type": None,
                },
            },
            "candidates": [{"title": "Acme Humidifier H100", "confidence": 0.61}],
            "debug_trace": {},
        }
        with patch.dict(os.environ, {"RETRIEVAL_ROUTER_DEBUG": "1"}, clear=False):
            result = apply_judge_selection_decision(
                router_result,
                identifiers={"brand": "Acme", "model": "H100"},
                judge_output=None,
                judge_debug={
                    "judge_considered": True,
                    "judge_called": False,
                    "judge_applied": False,
                    "reason": "high_confidence_router_result",
            },
        )

        self.assertEqual(
            result["debug_trace"]["judge_merge"],
            {
                "judge_considered": True,
                "judge_called": False,
                "judge_applied": False,
                "reason": "high_confidence_router_result",
            },
        )

    def test_extracted_helper_pipeline_matches_public_router_output(self) -> None:
        with (
            patch.dict(
                os.environ,
                {
                    "RETRIEVAL_ROUTER_DEBUG": "1",
                    "ENABLE_EXTERNAL_VISUAL_LOOKUP": "0",
                    "ENABLE_TEXT_RETAILER_SEARCH": "1",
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
                            product_name="Acme Humidifier H100 32oz",
                            price=49.99,
                            match_type="catalog_text_match",
                            confidence=0.7,
                        ),
                        build_price_result(
                            source_type="marketplace_enrichment",
                            source="amazon",
                            product_name="Acme Humidifier H100 Bundle",
                            price=89.99,
                            match_type="marketplace_api",
                            confidence=0.69,
                        ),
                    ]
                ),
            ),
            patch(
                "retrieval_router.enrich_retailer_matches",
                AsyncMock(return_value={"price_results": [], "eligible": True, "attempted": True}),
            ),
        ):
            identifiers = self._base_identifiers()
            result = asyncio.run(
                retrieve_candidates(
                    b"fixture",
                    self._base_crop_metadata(),
                    identifiers,
                    {"value": None, "source": None},
                )
            )

        extracted_evidence = _extract_router_evidence(identifiers, result["query_variants"])
        ranked_candidates = _score_candidates(
            result["candidates"],
            identifiers=identifiers,
            retailer_inference=result["retailer_inference"],
        )
        confidence_band, _reasoning = _compute_confidence_band(
            router_score=float(ranked_candidates[0]["confidence"]),
            judge_override=None,
            conflict_flags=result["conflict_flags"],
            evidence_strength=len(ranked_candidates),
            ranked_candidates=ranked_candidates,
        )
        top_candidate, selection_decision = _select_router_candidate(
            ranked_candidates,
            confidence_band=confidence_band,
            retailer_inference=result["retailer_inference"],
            extracted_evidence=extracted_evidence,
        )

        self.assertEqual(confidence_band, result["confidence_band"])
        self.assertEqual(top_candidate["title"], result["top_candidate"]["title"])
        self.assertEqual(selection_decision, result["selection_decision"])

    def test_exact_barcode_resolution_helper_checks_selected_candidate(self) -> None:
        self.assertTrue(_is_exact_barcode_resolution({"match_type": "exact_barcode"}))
        self.assertFalse(_is_exact_barcode_resolution({"match_type": "catalog_text_match"}))
        self.assertFalse(_is_exact_barcode_resolution(None))


if __name__ == "__main__":
    unittest.main()
