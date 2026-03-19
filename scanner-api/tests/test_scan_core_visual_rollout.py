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
                return_value=[CropProposal(box=(0, 0, 20, 20), crop=fake_image, source="contour", priority=1.0)],
            ),
            patch.object(scan_core, "assess_crop_quality", return_value=_quality()),
            patch.object(scan_core, "_extract_box", return_value=fake_image),
            patch.object(scan_core, "_resolve_barcode", return_value={"value": barcode, "source": "fixture" if barcode else None}),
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
            patch.object(scan_core, "search_crop_matches", AsyncMock(return_value=[])),
            patch.object(scan_core, "choose_best_candidate", return_value=_best_candidate()),
            patch.object(scan_core, "build_decision_evidence", return_value=["fixture evidence"]),
            patch.object(scan_core, "make_decision", AsyncMock(return_value=decision)),
            patch.object(scan_core, "_run_visual_candidate_lookup", return_value=visual_lookup_result) as lookup_mock,
        ):
            result = asyncio.run(scan_core.scan_image_bytes(b"fixture"))
        result["lookup_called"] = lookup_mock.called
        return result

    def test_barcode_first_path_skips_visual_lookup(self) -> None:
        result = self._run_scan(
            ocr_text="",
            barcode="1234567890123",
            visual_lookup_result={"source": "none", "matches": [], "top_match": None, "rank_score": 0.0, "reason": "unused"},
            decision={"action": "possible", "speech": "Possible hit.", "detail": "fixture", "evidence": ["barcode"]},
        )

        crop = result["crops"][0]
        self.assertFalse(result["lookup_called"])
        self.assertFalse(crop["retry_triggered"])
        self.assertEqual(crop["status"], "BARCODE_MATCH")
        self.assertEqual(crop["validation"], "pass")

    def test_weak_signal_triggers_visual_lookup_and_stays_failed_without_support(self) -> None:
        result = self._run_scan(
            ocr_text="blurred label",
            barcode=None,
            visual_lookup_result={"source": "none", "matches": [], "top_match": None, "rank_score": 0.0, "reason": "missing_serpapi_key"},
            decision={"action": "skip", "speech": None, "detail": None, "evidence": ["weak signal"]},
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
                "matches": [{"title": "Acme Coffee Pods", "rank": 1, "rank_score": 0.85}],
                "top_match": "Acme Coffee Pods",
                "rank_score": 0.85,
                "reason": "ok",
            },
            decision={"action": "skip", "speech": None, "detail": None, "evidence": ["visual only"]},
        )

        crop = result["crops"][0]
        self.assertTrue(result["lookup_called"])
        self.assertEqual(crop["status"], "VISUAL_CANDIDATE")
        self.assertEqual(crop["validation"], "fail")
        self.assertEqual(crop["decision_result"], "needs_review")

    def test_visual_and_ocr_agreement_can_pass(self) -> None:
        result = self._run_scan(
            ocr_text="humidifier",
            barcode=None,
            visual_lookup_result={
                "source": "google_lens",
                "matches": [{"title": "Acme Humidifier", "rank": 1, "rank_score": 0.85}],
                "top_match": "Acme Humidifier",
                "rank_score": 0.85,
                "reason": "ok",
            },
            decision={"action": "skip", "speech": None, "detail": None, "evidence": ["visual and OCR"]},
        )

        crop = result["crops"][0]
        self.assertTrue(result["lookup_called"])
        self.assertEqual(crop["status"], "VISUAL_ASSISTED_MATCH")
        self.assertEqual(crop["validation"], "pass")
        self.assertEqual(crop["visual_support"]["agreement_tokens"], ["humidifier"])


if __name__ == "__main__":
    unittest.main()
