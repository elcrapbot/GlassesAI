from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import scan_core
from detector import CropProposal


class FakeImage:
    shape = (40, 40, 3)
    size = 40 * 40 * 3


def _route() -> SimpleNamespace:
    return SimpleNamespace(crop_type="package_front_visual", route_reason="fixture")


def _quality() -> SimpleNamespace:
    return SimpleNamespace(quality_score=0.8, blur_score=0.9, glare_score=0.0, blockers=[])


def _visual_result() -> SimpleNamespace:
    return SimpleNamespace(
        as_dict=lambda: {
            "visual_candidates": [],
            "visual_signal_strength": 0.0,
            "best_visual_candidate": None,
            "visual_blocker": "reference_corpus_missing",
            "retrieval_mode": "blocked",
        }
    )


def _best_candidate() -> tuple[dict[str, object], list[dict[str, object]]]:
    return (
        {
            "confidence": 0.0,
            "estimated_value": 0.0,
            "product_name": None,
            "best_source": None,
            "match_type": None,
            "source_type": None,
            "page_url": None,
            "image_url": None,
            "query": None,
            "candidate_confidence": 0.0,
            "current_price": None,
            "regular_price": None,
            "sale_price": None,
            "price_type": "unknown",
            "member_only": False,
            "coupon_required": False,
            "promo_active": None,
        },
        [],
    )


class ScanCoreVisualRolloutTests(unittest.TestCase):
    def _run_scan(
        self,
        *,
        ocr_text: str,
        barcode: str | None,
        visual_lookup_result: dict[str, object],
        decision: dict[str, object],
    ) -> dict[str, object]:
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
                        box=(0, 0, 20, 20), crop=fake_image, source="contour", priority=1.0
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
                    "brand": None,
                    "model": None,
                    "ocr_confidence": 0.4 if ocr_text else 0.0,
                    "ocr_text": ocr_text,
                    "ocr_text_raw": ocr_text,
                    "ocr_engine": "easyocr" if ocr_text else "none",
                    "ocr_useful": bool(ocr_text),
                },
            ),
            patch.object(scan_core, "classify_crop_type", return_value=_route()),
            patch.object(scan_core, "retrieve_visual_candidates", return_value=_visual_result()),
            patch.object(scan_core, "parallel_lookup", AsyncMock(return_value=[])),
            patch.object(
                scan_core,
                "enrich_retailer_matches",
                AsyncMock(return_value=scan_core._empty_retailer_lookup()),
            ),
            patch.object(scan_core, "choose_best_candidate", return_value=_best_candidate()),
            patch.object(scan_core, "build_decision_evidence", return_value=["fixture evidence"]),
            patch.object(scan_core, "make_decision", AsyncMock(return_value=decision)),
            patch.object(
                scan_core, "_run_visual_candidate_lookup", return_value=visual_lookup_result
            ) as lookup_mock,
        ):
            result = asyncio.run(scan_core.scan_image_bytes(b"fixture"))
        result["lookup_called"] = lookup_mock.called
        return result

    def test_barcode_first_path_skips_visual_lookup(self) -> None:
        result = self._run_scan(
            ocr_text="",
            barcode="1234567890123",
            visual_lookup_result={
                "source": "none",
                "matches": [],
                "top_match": None,
                "rank_score": 0.0,
                "reason": "unused",
            },
            decision={
                "action": "possible",
                "speech": "Possible hit.",
                "detail": "fixture",
                "evidence": ["barcode"],
            },
        )

        crop = result["crops"][0]
        self.assertFalse(result["lookup_called"])
        self.assertFalse(crop["retry_triggered"])
        self.assertEqual(crop["status"], "BARCODE_MATCH")
        self.assertEqual(crop["validation"], "pass")
        self.assertTrue(crop["retailer_lookup"]["eligible"])

    def test_weak_signal_triggers_visual_lookup_and_stays_failed_without_support(self) -> None:
        result = self._run_scan(
            ocr_text="blurred label",
            barcode=None,
            visual_lookup_result={
                "source": "none",
                "matches": [],
                "top_match": None,
                "rank_score": 0.0,
                "reason": "missing_serpapi_key",
            },
            decision={
                "action": "skip",
                "speech": None,
                "detail": None,
                "evidence": ["weak signal"],
            },
        )

        crop = result["crops"][0]
        self.assertTrue(result["lookup_called"])
        self.assertTrue(crop["retry_triggered"])
        self.assertEqual(crop["status"], "WEAK_SIGNAL")
        self.assertEqual(crop["validation"], "fail")

    def test_visual_only_result_is_candidate_only(self) -> None:
        result = self._run_scan(
            ocr_text="",
            barcode=None,
            visual_lookup_result={
                "source": "google_lens",
                "matches": [
                    {"title": "Acme Coffee Pods", "rank": 1, "rank_score": 0.85, "confidence": 0.85}
                ],
                "top_match": "Acme Coffee Pods",
                "confidence": 0.85,
                "rank_score": 0.85,
                "reason": "ok",
            },
            decision={
                "action": "skip",
                "speech": None,
                "detail": None,
                "evidence": ["visual only"],
            },
        )

        crop = result["crops"][0]
        self.assertTrue(result["lookup_called"])
        self.assertEqual(crop["status"], "VISUAL_CANDIDATE")
        self.assertEqual(crop["validation"], "fail")
        self.assertEqual(crop["decision_result"], "needs_review")
        self.assertEqual(crop["retrieval_mode"], "live")
        self.assertEqual(crop["best_visual_candidate"]["product_name"], "Acme Coffee Pods")
        self.assertIsNone(crop["retrieval_failure_reason"])

    def test_visual_and_ocr_agreement_can_pass(self) -> None:
        result = self._run_scan(
            ocr_text="humidifier",
            barcode=None,
            visual_lookup_result={
                "source": "google_lens",
                "matches": [
                    {"title": "Acme Humidifier", "rank": 1, "rank_score": 0.85, "confidence": 0.85}
                ],
                "top_match": "Acme Humidifier",
                "confidence": 0.85,
                "rank_score": 0.85,
                "reason": "ok",
            },
            decision={
                "action": "skip",
                "speech": None,
                "detail": None,
                "evidence": ["visual and OCR"],
            },
        )

        crop = result["crops"][0]
        self.assertTrue(result["lookup_called"])
        self.assertEqual(crop["status"], "VISUAL_ASSISTED_MATCH")
        self.assertEqual(crop["validation"], "pass")
        self.assertEqual(crop["visual_support"]["agreement_tokens"], ["humidifier"])

    def test_below_threshold_skips_visual_lookup_retry(self) -> None:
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
                        box=(0, 0, 20, 20), crop=fake_image, source="contour", priority=0.1
                    )
                ],
            ),
            patch.object(
                scan_core,
                "assess_crop_quality",
                return_value=SimpleNamespace(
                    quality_score=0.2, blur_score=0.9, glare_score=0.0, blockers=[]
                ),
            ),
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
                    "ocr_confidence": 0.2,
                    "ocr_text": "weak",
                    "ocr_text_raw": "weak",
                    "ocr_engine": "easyocr",
                    "ocr_useful": True,
                },
            ),
            patch.object(scan_core, "classify_crop_type", return_value=_route()),
            patch.object(scan_core, "retrieve_visual_candidates", return_value=_visual_result()),
            patch.object(scan_core, "parallel_lookup", AsyncMock(return_value=[])),
            patch.object(
                scan_core,
                "enrich_retailer_matches",
                AsyncMock(
                    return_value={
                        **scan_core._empty_retailer_lookup(),
                        "attempted": False,
                        "query": "weak",
                        "skipped_reason": "below_threshold",
                    }
                ),
            ),
            patch.object(scan_core, "choose_best_candidate", return_value=_best_candidate()),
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
            patch.object(
                scan_core,
                "_run_visual_candidate_lookup",
                return_value={"source": "none", "matches": []},
            ) as lookup_mock,
        ):
            result = asyncio.run(scan_core.scan_image_bytes(b"fixture"))

        crop = result["crops"][0]
        self.assertFalse(lookup_mock.called)
        self.assertTrue(crop["retry_triggered"])
        self.assertEqual(crop["visual_lookup"]["reason"], "below_visual_lookup_threshold")
        self.assertEqual(crop["retailer_lookup"]["skipped_reason"], "below_threshold")

    def test_marketplace_enrichment_is_merged_into_candidates(self) -> None:
        fake_image = FakeImage()
        retailer_candidate = scan_core.PriceResult(
            source_type="marketplace_enrichment",
            source="amazon",
            price=19.99,
            product_name="Acme Humidifier",
            match_type="marketplace_api",
            confidence=0.82,
            page_url="https://example.test/item",
        )
        retailer_lookup = {
            "top_match": {
                "provider": "amazon",
                "provider_product_id": "A1",
                "title": "Acme Humidifier",
                "confidence": 0.82,
            },
            "alternative_matches": [],
            "providers_checked": ["amazon"],
            "cache_hit": False,
            "lookup_path": ["amazon"],
            "raw_provider_summaries": [{"provider": "amazon", "status": "live", "reason": "ok"}],
            "price_results": [retailer_candidate],
            "attempted": True,
            "query": "Acme Humidifier",
            "skipped_reason": None,
        }
        choose_best_side_effect = [
            _best_candidate(),
            (
                {
                    "confidence": 0.77,
                    "estimated_value": 19.99,
                    "product_name": "Acme Humidifier",
                    "best_source": "amazon",
                    "match_type": "marketplace_api",
                    "source_type": "marketplace_enrichment",
                    "page_url": "https://example.test/item",
                    "image_url": None,
                    "query": "Acme Humidifier",
                    "candidate_confidence": 0.82,
                    "current_price": 19.99,
                    "regular_price": 19.99,
                    "sale_price": None,
                    "price_type": "regular",
                    "member_only": False,
                    "coupon_required": False,
                    "promo_active": None,
                },
                [
                    {
                        "confidence": 0.77,
                        "estimated_value": 19.99,
                        "product_name": "Acme Humidifier",
                        "best_source": "amazon",
                        "match_type": "marketplace_api",
                        "source_type": "marketplace_enrichment",
                        "page_url": "https://example.test/item",
                        "image_url": None,
                        "query": "Acme Humidifier",
                        "candidate_confidence": 0.82,
                        "current_price": 19.99,
                        "regular_price": 19.99,
                        "sale_price": None,
                        "price_type": "regular",
                        "member_only": False,
                        "coupon_required": False,
                        "promo_active": None,
                    }
                ],
            ),
        ]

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
                        box=(0, 0, 20, 20), crop=fake_image, source="contour", priority=1.0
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
                    "brand": "Acme",
                    "model": None,
                    "ocr_confidence": 0.8,
                    "ocr_text": "Acme Humidifier",
                    "ocr_text_raw": "Acme Humidifier",
                    "ocr_engine": "easyocr",
                    "ocr_useful": True,
                },
            ),
            patch.object(scan_core, "classify_crop_type", return_value=_route()),
            patch.object(scan_core, "retrieve_visual_candidates", return_value=_visual_result()),
            patch.object(scan_core, "parallel_lookup", AsyncMock(return_value=[])),
            patch.object(
                scan_core, "enrich_retailer_matches", AsyncMock(return_value=retailer_lookup)
            ) as enrich_mock,
            patch.object(
                scan_core, "choose_best_candidate", side_effect=choose_best_side_effect
            ) as choose_best_mock,
            patch.object(scan_core, "build_decision_evidence", return_value=["fixture evidence"]),
            patch.object(
                scan_core,
                "make_decision",
                AsyncMock(
                    return_value={
                        "action": "possible",
                        "speech": "Possible hit.",
                        "detail": "marketplace",
                        "evidence": ["marketplace"],
                    }
                ),
            ),
            patch.object(
                scan_core,
                "_run_visual_candidate_lookup",
                return_value={
                    "source": "none",
                    "matches": [],
                    "top_match": None,
                    "rank_score": 0.0,
                    "reason": "unused",
                },
            ),
        ):
            result = asyncio.run(scan_core.scan_image_bytes(b"fixture"))

        crop = result["crops"][0]
        self.assertEqual(enrich_mock.await_count, 1)
        self.assertEqual(choose_best_mock.call_count, 2)
        self.assertEqual(crop["retailer_lookup"]["providers_checked"], ["amazon"])
        self.assertTrue(crop["retailer_lookup"]["attempted"])
        self.assertEqual(crop["best_candidate"]["source_type"], "marketplace_enrichment")
        self.assertEqual(crop["candidate_matches"][0]["source_type"], "marketplace_enrichment")
        self.assertEqual(result["meta"]["searched_item_count"], 1)
        self.assertEqual(result["meta"]["marketplace_search_eligible_count"], 1)

    def test_search_limit_reports_unsearched_crop_honestly(self) -> None:
        fake_image = FakeImage()
        proposals = [
            CropProposal(box=(0, 0, 20, 20), crop=fake_image, source="contour", priority=1.0),
            CropProposal(box=(20, 0, 20, 20), crop=fake_image, source="contour", priority=0.9),
        ]
        with (
            patch.object(scan_core, "numpy_available", True),
            patch.object(scan_core, "opencv_available", True),
            patch.object(scan_core, "decode_image_bytes", return_value=fake_image),
            patch.object(scan_core, "_prepare_barcode_image", return_value=fake_image),
            patch.object(scan_core, "_prepare_image", return_value=fake_image),
            patch.object(
                scan_core, "_merge_proposals_with_barcode_regions", return_value=proposals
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
                    "brand": "Acme",
                    "model": None,
                    "ocr_confidence": 0.8,
                    "ocr_text": "Acme Humidifier",
                    "ocr_text_raw": "Acme Humidifier",
                    "ocr_engine": "easyocr",
                    "ocr_useful": True,
                },
            ),
            patch.object(scan_core, "classify_crop_type", return_value=_route()),
            patch.object(scan_core, "retrieve_visual_candidates", return_value=_visual_result()),
            patch.object(scan_core, "parallel_lookup", AsyncMock(return_value=[])),
            patch.object(
                scan_core,
                "enrich_retailer_matches",
                AsyncMock(return_value=scan_core._empty_retailer_lookup()),
            ) as enrich_mock,
            patch.object(scan_core, "choose_best_candidate", return_value=_best_candidate()),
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
            patch.object(
                scan_core,
                "_run_visual_candidate_lookup",
                return_value={
                    "source": "none",
                    "matches": [],
                    "top_match": None,
                    "rank_score": 0.0,
                    "reason": "unused",
                },
            ),
        ):
            result = asyncio.run(
                scan_core.scan_image_bytes(b"fixture", scan_core.ScanOptions(max_item_searches=1))
            )

        self.assertEqual(enrich_mock.await_count, 1)
        self.assertEqual(result["meta"]["searched_item_count"], 1)
        self.assertEqual(result["meta"]["configured_search_limit"], 1)
        self.assertEqual(result["meta"]["marketplace_search_eligible_count"], 1)
        self.assertEqual(
            result["crops"][1]["retailer_lookup"]["skipped_reason"], "search_limit_reached"
        )
        self.assertFalse(result["crops"][1]["retailer_lookup"]["eligible"])


if __name__ == "__main__":
    unittest.main()
