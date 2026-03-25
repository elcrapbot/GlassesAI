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
from retrieval_router import apply_judge_selection_decision


class FakeImage:
    shape = (40, 40, 3)
    size = 40 * 40 * 3


def _route() -> SimpleNamespace:
    return SimpleNamespace(crop_type="package_front_visual", route_reason="fixture")


def _quality() -> SimpleNamespace:
    return SimpleNamespace(quality_score=0.8, blur_score=0.9, glare_score=0.0, blockers=[])


class JudgeAffectsSelectionTests(unittest.TestCase):
    def _base_router_result(self) -> dict[str, object]:
        return {
            "status": "ok",
            "strategy_order": ["text_lookup"],
            "retailer_inference": {"amazon_score": 0.2},
            "evidence": ["fixture router result"],
            "errors": [],
            "price_results": [],
            "retailer_lookup": {**scan_core._empty_retailer_lookup(), "eligible": True},
            "visual_lookup": None,
            "visual_result": {
                "visual_candidates": [],
                "visual_signal_strength": 0.0,
                "best_visual_candidate": None,
                "visual_blocker": None,
                "retrieval_mode": "blocked",
            },
            "query_variants": {},
            "extracted_evidence": {"extracted_brand": "Acme", "extracted_model": "H100"},
            "conflict_flags": {
                "conflicting_brands": False,
                "near_tied_identities": True,
                "no_meaningful_ocr_overlap": False,
                "no_price_across_top_candidates": False,
            },
            "confidence_band": "low",
            "confidence_band_reasoning": ["fixture"],
            "debug_trace": {"judge_merge": {"judge_considered": True, "judge_called": True, "judge_applied": True}},
        }

    def _run_scan(
        self,
        *,
        retrieve_result: dict[str, object],
        judge_result: scan_core.JudgeCallResult,
    ) -> tuple[dict[str, object], AsyncMock]:
        fake_image = FakeImage()
        decision_mock = AsyncMock(
            return_value={
                "action": "possible",
                "speech": "Possible hit.",
                "detail": "fixture",
                "evidence": ["router candidate"],
            }
        )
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
                        box=(0, 0, 20, 20), crop=fake_image, source="contour", priority=1.0
                    )
                ],
            ),
            patch.object(scan_core, "assess_crop_quality", return_value=_quality()),
            patch.object(scan_core, "_extract_box", return_value=fake_image),
            patch.object(
                scan_core,
                "_resolve_barcode",
                return_value={"value": None, "source": None},
            ),
            patch.object(
                scan_core,
                "extract_identifiers",
                return_value={
                    "brand": "Acme",
                    "model": "H100",
                    "extracted_brand": "Acme",
                    "extracted_model": "H100",
                    "ocr_confidence": 0.88,
                    "ocr_text": "Acme Humidifier H100",
                    "ocr_text_raw": "Acme Humidifier H100",
                    "ocr_engine": "easyocr",
                    "ocr_useful": True,
                },
            ),
            patch.object(scan_core, "classify_crop_type", return_value=_route()),
            patch.object(scan_core, "retrieve_candidates", AsyncMock(return_value=retrieve_result)),
            patch.object(scan_core, "judge_selection", AsyncMock(return_value=judge_result)),
            patch.object(scan_core, "build_decision_evidence", return_value=["fixture evidence"]),
            patch.object(scan_core, "make_decision", decision_mock),
        ):
            result = asyncio.run(scan_core.scan_image_bytes(b"fixture"))
        return result, decision_mock

    def test_judge_selected_candidate_overrides_best_candidate(self) -> None:
        retrieve_result = {
            **self._base_router_result(),
            "candidates": [
                {
                    "title": "Acme Humidifier H100",
                    "brand": "Acme",
                    "model": "H100",
                    "source": "local_catalog",
                    "source_type": "lookup",
                    "confidence": 0.91,
                    "match_type": "catalog_text_match",
                    "price": 49.99,
                },
                {
                    "title": "Acme Humidifier H100 Special",
                    "brand": "Acme",
                    "model": "H100-S",
                    "source": "amazon",
                    "source_type": "marketplace_enrichment",
                    "confidence": 0.58,
                    "match_type": "catalog_text_match",
                    "price": 79.99,
                },
            ],
            "selection_decision": {
                "decision": "unresolved",
                "selected_candidate_index": None,
                "confidence_band": "unresolved",
                "reasoning": ["fixture"],
                "corrected_fields": {"brand": "Acme", "model": "H100", "product_type": None},
            },
            "selected_candidate_index": 1,
        }
        judge_result = scan_core.JudgeCallResult(
            output={
                "decision": "select_candidate",
                "selected_candidate_index": 1,
                "confidence_band": "medium",
                "reasoning": ["judge preferred candidate 1"],
                "corrected_fields": {
                    "brand": "Acme",
                    "model": "H100-S",
                    "product_type": "humidifier",
                },
            },
            reason="judge_returned_output",
            provider="openrouter",
            called=True,
        )

        result, decision_mock = self._run_scan(
            retrieve_result=retrieve_result,
            judge_result=judge_result,
        )

        decided_candidate = decision_mock.await_args.args[0]
        self.assertEqual(decided_candidate["product_name"], "Acme Humidifier H100 Special")
        self.assertEqual(result["crops"][0]["best_candidate"]["product_name"], "Acme Humidifier H100 Special")
        self.assertEqual(result["crops"][0]["selected_candidate_index"], 1)

    def test_judge_unresolved_forces_unresolved_crop_status(self) -> None:
        retrieve_result = {
            **self._base_router_result(),
            "candidates": [
                {
                    "title": "Acme Humidifier H100",
                    "brand": "Acme",
                    "model": "H100",
                    "source": "local_catalog",
                    "source_type": "lookup",
                    "confidence": 0.7,
                    "match_type": "catalog_text_match",
                    "price": 49.99,
                }
            ],
            "selection_decision": {
                "decision": "select_candidate",
                "selected_candidate_index": 0,
                "confidence_band": "low",
                "reasoning": ["fixture"],
                "corrected_fields": {"brand": "Acme", "model": "H100", "product_type": None},
            },
        }
        judge_result = scan_core.JudgeCallResult(
            output={
                "decision": "unresolved",
                "selected_candidate_index": None,
                "confidence_band": "unresolved",
                "reasoning": ["judge left unresolved"],
                "corrected_fields": {
                    "brand": "Acme",
                    "model": "H100",
                    "product_type": None,
                },
            },
            reason="judge_returned_output",
            provider="openrouter",
            called=True,
        )

        result, _decision_mock = self._run_scan(
            retrieve_result=retrieve_result,
            judge_result=judge_result,
        )

        self.assertEqual(result["crops"][0]["status"], "unresolved")
        self.assertEqual(
            result["crops"][0]["retrieval_router"]["selection_decision"]["decision"],
            "unresolved",
        )

    def test_barcode_present_but_not_exact_barcode_allows_corrections(self) -> None:
        result = apply_judge_selection_decision(
            {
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
                "candidates": [
                    {
                        "title": "Acme Humidifier H100",
                        "match_type": "catalog_text_match",
                    }
                ],
                "debug_trace": {},
            },
            identifiers={
                "upc": "012345678901",
                "extracted_model": None,
            },
            judge_output={
                "decision": "select_candidate",
                "selected_candidate_index": 0,
                "confidence_band": "medium",
                "reasoning": ["judge corrected model"],
                "corrected_fields": {
                    "brand": "Acme",
                    "model": "ZX9",
                    "product_type": "humidifier",
                },
            },
            judge_debug={
                "judge_considered": True,
                "judge_called": True,
                "judge_applied": False,
                "reason": "judge_returned_output",
            },
        )

        self.assertEqual(result["selection_decision"]["corrected_fields"]["model"], "ZX9")

    def test_exact_barcode_blocks_judge_brand_model_corrections(self) -> None:
        result = apply_judge_selection_decision(
            {
                "selection_decision": {
                    "decision": "select_candidate",
                    "selected_candidate_index": 0,
                    "confidence_band": "high",
                    "reasoning": ["router matched barcode"],
                    "corrected_fields": {
                        "brand": "Acme",
                        "model": "H100",
                        "product_type": None,
                    },
                },
                "candidates": [
                    {
                        "title": "Acme Humidifier H100",
                        "match_type": "exact_barcode",
                    }
                ],
                "debug_trace": {},
            },
            identifiers={
                "upc": "012345678901",
                "extracted_model": None,
            },
            judge_output={
                "decision": "select_candidate",
                "selected_candidate_index": 0,
                "confidence_band": "high",
                "reasoning": ["judge corrected model"],
                "corrected_fields": {
                    "brand": "Other",
                    "model": "ZX9",
                    "product_type": "humidifier",
                },
            },
            judge_debug={
                "judge_considered": True,
                "judge_called": True,
                "judge_applied": False,
                "reason": "judge_returned_output",
            },
        )

        self.assertEqual(result["selection_decision"]["corrected_fields"]["brand"], "Acme")
        self.assertEqual(result["selection_decision"]["corrected_fields"]["model"], "H100")
        self.assertEqual(result["selection_decision"]["corrected_fields"]["product_type"], "humidifier")


if __name__ == "__main__":
    unittest.main()
