from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import scan_core
from detector import CropProposal
from lookup_engine import build_price_result


class FakeImage:
    shape = (40, 40, 3)
    size = 40 * 40 * 3


def _route() -> SimpleNamespace:
    return SimpleNamespace(crop_type="package_front_visual", route_reason="fixture")


def _quality() -> SimpleNamespace:
    return SimpleNamespace(quality_score=0.8, blur_score=0.9, glare_score=0.0, blockers=[])


class ScanCoreVisualRolloutTests(unittest.TestCase):
    def _router_result(
        self,
        *,
        price_results: list[dict[str, object]] | None = None,
        candidates: list[dict[str, object]] | None = None,
        selection_decision: dict[str, object] | None = None,
        confidence_band: str = "unresolved",
        conflict_flags: dict[str, bool] | None = None,
        debug_trace: dict[str, object] | None = None,
    ) -> dict[str, object]:
        return {
            "status": "unresolved" if confidence_band == "unresolved" else "ok",
            "strategy_order": ["text_lookup", "retailer_search"],
            "retailer_inference": {"amazon_score": 0.4},
            "evidence": ["fixture router result"],
            "errors": [],
            "price_results": price_results or [],
            "retailer_lookup": {**scan_core._empty_retailer_lookup(), "eligible": True},
            "visual_lookup": None,
            "visual_result": {
                "visual_candidates": [],
                "visual_signal_strength": 0.0,
                "best_visual_candidate": None,
                "visual_blocker": None,
                "retrieval_mode": "blocked",
            },
            "candidates": candidates or [],
            "selection_decision": selection_decision
            or {
                "decision": "unresolved",
                "selected_candidate_index": None,
                "confidence_band": "unresolved",
                "reasoning": ["no candidate cleared the resolution threshold"],
                "corrected_fields": {
                    "brand": "Acme",
                    "model": "H100",
                    "product_type": None,
                },
            },
            "query_variants": {},
            "extracted_evidence": {"extracted_brand": "Acme", "extracted_model": "H100"},
            "conflict_flags": conflict_flags
            or {
                "conflicting_brands": False,
                "near_tied_identities": False,
                "no_meaningful_ocr_overlap": False,
                "no_price_across_top_candidates": False,
            },
            "confidence_band": confidence_band,
            "confidence_band_reasoning": ["fixture"],
            "debug_trace": debug_trace or {},
        }

    def _run_scan(
        self,
        *,
        proposal_source: str = "contour",
        barcode: str | None = None,
        retrieve_result: dict[str, object],
        judge_result: scan_core.JudgeCallResult | None = None,
    ) -> dict[str, object]:
        fake_image = FakeImage()
        with (
            patch.dict(os.environ, {"RETRIEVAL_ROUTER_DEBUG": "1"}, clear=False),
            patch.object(scan_core, "numpy_available", True),
            patch.object(scan_core, "opencv_available", True),
            patch.object(scan_core, "decode_image_bytes", return_value=fake_image),
            patch.object(scan_core, "_prepare_barcode_image", return_value=fake_image),
            patch.object(scan_core, "_prepare_image", return_value=fake_image),
            patch.object(
                scan_core,
                "_merge_proposals_with_barcode_regions",
                return_value=[
                    CropProposal(
                        box=(0, 0, 20, 20), crop=fake_image, source=proposal_source, priority=1.0
                    )
                ],
            ),
            patch.object(scan_core, "assess_crop_quality", return_value=_quality()),
            patch.object(scan_core, "_extract_box", return_value=fake_image),
            patch.object(
                scan_core,
                "_resolve_barcode",
                return_value={"value": barcode, "source": "fixture" if barcode else None},
            ),
            patch.object(
                scan_core,
                "extract_identifiers",
                return_value={
                    "brand": "Acme",
                    "model": "H100",
                    "ocr_confidence": 0.88,
                    "ocr_text": "Acme Humidifier H100",
                    "ocr_text_raw": "Acme Humidifier H100",
                    "ocr_engine": "easyocr",
                    "ocr_useful": True,
                },
            ),
            patch.object(scan_core, "classify_crop_type", return_value=_route()),
            patch.object(scan_core, "retrieve_candidates", AsyncMock(return_value=retrieve_result)),
            patch.object(
                scan_core,
                "judge_selection",
                AsyncMock(
                    return_value=judge_result
                    or scan_core.JudgeCallResult(
                        output=None,
                        reason="provider_disabled",
                        provider="openrouter",
                        called=False,
                    )
                ),
            ) as judge_mock,
            patch.object(scan_core, "build_decision_evidence", return_value=["fixture evidence"]),
            patch.object(
                scan_core,
                "make_decision",
                AsyncMock(
                    return_value={
                        "action": "possible",
                        "speech": "Possible hit.",
                        "detail": "fixture",
                        "evidence": ["router candidate"],
                    }
                ),
            ),
        ):
            result = asyncio.run(scan_core.scan_image_bytes(b"fixture"))
        result["_judge_await_count"] = judge_mock.await_count
        return result

    def test_external_visual_lookup_can_run_for_non_weak_crop(self) -> None:
        router_price = build_price_result(
            source_type="external_visual",
            source="google_lens",
            product_name="Acme Humidifier H100",
            match_type="visual_lookup",
            confidence=0.85,
        )
        result = self._run_scan(
            retrieve_result={
                "status": "ok",
                "strategy_order": ["text_lookup", "retailer_search", "external_visual_lookup"],
                "retailer_inference": {"amazon_score": 0.8},
                "evidence": ["amazon-likely crop used visual corroboration"],
                "errors": [],
                "price_results": [router_price],
                "retailer_lookup": {**scan_core._empty_retailer_lookup(), "eligible": True},
                "visual_lookup": {
                    "source": "google_lens",
                    "matches": [{"title": "Acme Humidifier H100", "rank_score": 0.85}],
                    "top_match": "Acme Humidifier H100",
                    "rank_score": 0.85,
                    "confidence": 0.85,
                    "reason": "ok",
                },
                "visual_result": {
                    "visual_candidates": [],
                    "visual_signal_strength": 0.85,
                    "best_visual_candidate": {"product_name": "Acme Humidifier H100"},
                    "visual_blocker": None,
                    "retrieval_mode": "live",
                },
            }
        )

        crop = result["crops"][0]
        self.assertTrue(crop["retry_triggered"])
        self.assertEqual(crop["visual_lookup"]["source"], "google_lens")
        self.assertEqual(crop["retrieval_router"]["strategy_order"][-1], "external_visual_lookup")
        self.assertEqual(crop["retrieval_mode"], "live")

    def test_marketplace_router_result_updates_meta_counts(self) -> None:
        retailer_candidate = build_price_result(
            source_type="marketplace_enrichment",
            source="amazon",
            product_name="Acme Humidifier H100",
            price=19.99,
            match_type="marketplace_api",
            confidence=0.82,
            page_url="https://example.test/item",
        )
        result = self._run_scan(
            retrieve_result={
                "status": "ok",
                "strategy_order": ["text_lookup", "retailer_search"],
                "retailer_inference": {"amazon_score": 0.7},
                "evidence": ["retailer search returned offer"],
                "errors": [],
                "price_results": [retailer_candidate],
                "retailer_lookup": {
                    **scan_core._empty_retailer_lookup(),
                    "top_match": {"provider": "amazon", "title": "Acme Humidifier H100"},
                    "providers_checked": ["amazon"],
                    "lookup_path": ["amazon"],
                    "price_results": [retailer_candidate],
                    "attempted": True,
                    "eligible": True,
                },
                "visual_lookup": None,
                "visual_result": {
                    "visual_candidates": [],
                    "visual_signal_strength": 0.0,
                    "best_visual_candidate": None,
                    "visual_blocker": None,
                    "retrieval_mode": "blocked",
                },
            }
        )

        crop = result["crops"][0]
        self.assertTrue(crop["retailer_lookup"]["attempted"])
        self.assertEqual(crop["retailer_lookup"]["providers_checked"], ["amazon"])
        self.assertEqual(result["meta"]["searched_item_count"], 1)
        self.assertEqual(result["meta"]["marketplace_search_eligible_count"], 1)

    def test_barcode_detector_crop_without_decoded_barcode_still_runs_ocr(self) -> None:
        fake_image = FakeImage()
        with (
            patch.object(scan_core, "numpy_available", True),
            patch.object(scan_core, "opencv_available", True),
            patch.object(scan_core, "decode_image_bytes", return_value=fake_image),
            patch.object(scan_core, "_prepare_barcode_image", return_value=fake_image),
            patch.object(scan_core, "_prepare_image", return_value=fake_image),
            patch.object(
                scan_core,
                "_merge_proposals_with_barcode_regions",
                return_value=[
                    CropProposal(
                        box=(0, 0, 20, 20),
                        crop=fake_image,
                        source="barcode_detector",
                        priority=1.0,
                    )
                ],
            ),
            patch.object(scan_core, "assess_crop_quality", return_value=_quality()),
            patch.object(scan_core, "_extract_box", return_value=fake_image),
            patch.object(
                scan_core, "_resolve_barcode", return_value={"value": None, "source": None}
            ),
            patch.object(
                scan_core,
                "extract_identifiers",
                return_value={
                    "brand": None,
                    "model": None,
                    "ocr_confidence": 0.55,
                    "ocr_text": "Acme text",
                    "ocr_text_raw": "Acme text",
                    "ocr_engine": "easyocr",
                    "ocr_useful": True,
                },
            ) as ocr_mock,
            patch.object(scan_core, "classify_crop_type", return_value=_route()),
            patch.object(
                scan_core,
                "retrieve_candidates",
                AsyncMock(
                    return_value={
                        "status": "unresolved",
                        "strategy_order": ["text_lookup"],
                        "retailer_inference": {},
                        "evidence": [],
                        "errors": [],
                        "price_results": [],
                        "retailer_lookup": {**scan_core._empty_retailer_lookup(), "eligible": True},
                        "visual_lookup": None,
                        "visual_result": {
                            "visual_candidates": [],
                            "visual_signal_strength": 0.0,
                            "best_visual_candidate": None,
                            "visual_blocker": "no_matches",
                            "retrieval_mode": "blocked",
                        },
                    }
                ),
            ),
            patch.object(scan_core, "build_decision_evidence", return_value=["fixture evidence"]),
            patch.object(
                scan_core,
                "make_decision",
                AsyncMock(
                    return_value={
                        "action": "skip",
                        "speech": None,
                        "detail": None,
                        "evidence": ["weak signal"],
                    }
                ),
            ),
        ):
            asyncio.run(scan_core.scan_image_bytes(b"fixture"))

        self.assertGreaterEqual(ocr_mock.call_count, 1)

    def test_missing_input_file_returns_structured_error(self) -> None:
        result = asyncio.run(
            scan_core.scan_image_path(Path("/definitely/missing/input-file.jpg"))
        )

        self.assertEqual(result["meta"]["error"], "missing_input_file")
        self.assertEqual(result["decisions"][0]["action"], "skip")

    def test_live_scan_path_invokes_judge_on_unresolved_crop(self) -> None:
        router_price = build_price_result(
            source_type="lookup",
            source="local_catalog",
            product_name="Acme Humidifier H100",
            price=49.99,
            match_type="catalog_text_match",
            confidence=0.46,
        )
        result = self._run_scan(
            retrieve_result=self._router_result(
                price_results=[router_price],
                candidates=[
                    {
                        "title": "Acme Humidifier H100",
                        "brand": "Acme",
                        "model": "H100",
                        "source": "local_catalog",
                        "confidence": 0.46,
                        "match_type": "catalog_text_match",
                        "score_reasons": ["OCR/title overlap"],
                    }
                ],
                confidence_band="unresolved",
            ),
            judge_result=scan_core.JudgeCallResult(
                output={
                    "decision": "select_candidate",
                    "selected_candidate_index": 0,
                    "confidence_band": "low",
                    "reasoning": ["judge corroborated candidate"],
                    "corrected_fields": {
                        "brand": "Acme",
                        "model": "H100",
                        "product_type": "humidifier",
                    },
                },
                reason="judge_returned_output",
                provider="openrouter",
                called=True,
            ),
        )

        self.assertEqual(result["_judge_await_count"], 1)
        self.assertEqual(
            result["crops"][0]["retrieval_router"]["selection_decision"]["decision"],
            "select_candidate",
        )
        self.assertEqual(
            result["crops"][0]["retrieval_router"]["debug_trace"]["judge_merge"]["reason"],
            "merged",
        )

    def test_live_scan_path_skips_judge_on_high_confidence_exact_match(self) -> None:
        barcode_price = build_price_result(
            source_type="lookup",
            source="amazon",
            product_name="Acme Humidifier H100",
            price=49.99,
            match_type="barcode",
            confidence=0.92,
        )
        result = self._run_scan(
            barcode="012345678901",
            retrieve_result=self._router_result(
                price_results=[barcode_price],
                candidates=[
                    {
                        "title": "Acme Humidifier H100",
                        "brand": "Acme",
                        "model": "H100",
                        "source": "amazon",
                        "confidence": 0.92,
                        "match_type": "barcode",
                        "score_reasons": ["exact barcode match"],
                    }
                ],
                selection_decision={
                    "decision": "select_candidate",
                    "selected_candidate_index": 0,
                    "confidence_band": "high",
                    "reasoning": ["exact barcode match"],
                    "corrected_fields": {
                        "brand": None,
                        "model": None,
                        "product_type": None,
                    },
                },
                confidence_band="high",
            ),
        )

        self.assertEqual(result["_judge_await_count"], 0)
        self.assertEqual(
            result["crops"][0]["retrieval_router"]["debug_trace"]["judge_merge"]["reason"],
            "exact_barcode_match",
        )

    def test_live_scan_path_records_provider_disabled_reason(self) -> None:
        router_price = build_price_result(
            source_type="lookup",
            source="local_catalog",
            product_name="Acme Humidifier H100",
            price=49.99,
            match_type="catalog_text_match",
            confidence=0.46,
        )
        result = self._run_scan(
            retrieve_result=self._router_result(
                price_results=[router_price],
                candidates=[
                    {
                        "title": "Acme Humidifier H100",
                        "brand": "Acme",
                        "model": "H100",
                        "source": "local_catalog",
                        "confidence": 0.46,
                        "match_type": "catalog_text_match",
                        "score_reasons": ["OCR/title overlap"],
                    }
                ],
                confidence_band="low",
            ),
            judge_result=scan_core.JudgeCallResult(
                output=None,
                reason="provider_disabled",
                provider="openrouter",
                called=False,
            ),
        )

        self.assertEqual(
            result["crops"][0]["retrieval_router"]["debug_trace"]["judge_merge"]["reason"],
            "provider_disabled",
        )
        self.assertFalse(
            result["crops"][0]["retrieval_router"]["debug_trace"]["judge_merge"]["judge_called"]
        )

    def test_live_scan_path_records_timeout_reason(self) -> None:
        router_price = build_price_result(
            source_type="lookup",
            source="local_catalog",
            product_name="Acme Humidifier H100",
            price=49.99,
            match_type="catalog_text_match",
            confidence=0.46,
        )
        result = self._run_scan(
            retrieve_result=self._router_result(
                price_results=[router_price],
                candidates=[
                    {
                        "title": "Acme Humidifier H100",
                        "brand": "Acme",
                        "model": "H100",
                        "source": "local_catalog",
                        "confidence": 0.46,
                        "match_type": "catalog_text_match",
                        "score_reasons": ["OCR/title overlap"],
                    }
                ],
                confidence_band="low",
            ),
            judge_result=scan_core.JudgeCallResult(
                output=None,
                reason="timeout",
                provider="openrouter",
                called=True,
                error="request timed out",
            ),
        )

        self.assertEqual(
            result["crops"][0]["retrieval_router"]["debug_trace"]["judge_merge"]["reason"],
            "timeout",
        )
        self.assertTrue(
            result["crops"][0]["retrieval_router"]["debug_trace"]["judge_merge"]["judge_called"]
        )

    def test_live_scan_path_invalid_judge_output_falls_back_safely(self) -> None:
        router_price = build_price_result(
            source_type="lookup",
            source="local_catalog",
            product_name="Acme Humidifier H100",
            price=49.99,
            match_type="catalog_text_match",
            confidence=0.46,
        )
        result = self._run_scan(
            retrieve_result=self._router_result(
                price_results=[router_price],
                candidates=[
                    {
                        "title": "Acme Humidifier H100",
                        "brand": "Acme",
                        "model": "H100",
                        "source": "local_catalog",
                        "confidence": 0.46,
                        "match_type": "catalog_text_match",
                        "score_reasons": ["OCR/title overlap"],
                    }
                ],
                confidence_band="low",
            ),
            judge_result=scan_core.JudgeCallResult(
                output={
                    "decision": "unresolved",
                    "selected_candidate_index": 0,
                    "confidence_band": "unresolved",
                    "reasoning": ["bad contract"],
                    "corrected_fields": {
                        "brand": None,
                        "model": None,
                        "product_type": None,
                    },
                },
                reason="judge_returned_output",
                provider="openrouter",
                called=True,
            ),
        )

        self.assertEqual(
            result["crops"][0]["retrieval_router"]["selection_decision"]["decision"],
            "unresolved",
        )
        self.assertEqual(
            result["crops"][0]["retrieval_router"]["debug_trace"]["judge_merge"]["reason"],
            "invalid_output",
        )


if __name__ == "__main__":
    unittest.main()
