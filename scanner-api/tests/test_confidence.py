from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from confidence import choose_best_candidate, score_candidate
from lookup_engine import PriceResult


class ConfidenceCalibrationTests(unittest.TestCase):
    def test_exact_barcode_lookup_stays_dominant_over_marketplace_title_match(self) -> None:
        identifiers = {
            "upc": "123456789012",
            "ocr_text": "Acme Humidifier",
            "ocr_confidence": 0.9,
            "brand": "Acme",
            "model": "H100",
            "visual_signal_strength": 0.85,
            "visual_support_score": 0.0,
            "visual_agreement_count": 0,
        }
        barcode_candidate = PriceResult(
            source_type="lookup",
            source="local_catalog",
            price=59.99,
            product_name="Acme Humidifier H100",
            match_type="exact_barcode",
            confidence=1.0,
        )
        marketplace_candidate = PriceResult(
            source_type="marketplace_enrichment",
            source="amazon",
            price=64.99,
            product_name="Acme Humidifier H100 Replacement Filter Bundle",
            match_type="marketplace_api",
            confidence=0.88,
        )

        best, scored = choose_best_candidate(
            identifiers, [marketplace_candidate, barcode_candidate]
        )

        self.assertEqual(best["source_type"], "lookup")
        self.assertGreater(scored[1]["confidence"], scored[0]["confidence"])
        self.assertGreaterEqual(best["confidence"], 0.9)

    def test_marketplace_candidate_with_visual_only_support_stays_below_analysis_threshold(
        self,
    ) -> None:
        identifiers = {
            "upc": None,
            "ocr_text": "humidifier",
            "ocr_confidence": 0.45,
            "brand": None,
            "model": None,
            "visual_signal_strength": 0.9,
            "visual_support_score": 0.0,
            "visual_agreement_count": 0,
            "crop_quality_score": 0.35,
            "quality_blockers": ["crop_too_wide_or_ambiguous"],
        }
        candidate = PriceResult(
            source_type="marketplace_enrichment",
            source="amazon",
            price=54.99,
            product_name="Premium Air Purifier Filter Set",
            match_type="marketplace_api",
            confidence=0.86,
        )

        scored = score_candidate(identifiers, candidate)

        self.assertLess(scored["confidence"], 0.6)

    def test_marketplace_candidate_with_ocr_and_visual_agreement_can_cross_threshold(self) -> None:
        identifiers = {
            "upc": None,
            "ocr_text": "Acme humidifier H100",
            "ocr_confidence": 0.86,
            "brand": "Acme",
            "model": "H100",
            "visual_signal_strength": 0.85,
            "visual_support_score": 0.92,
            "visual_agreement_count": 2,
            "crop_quality_score": 0.88,
            "quality_blockers": [],
        }
        candidate = PriceResult(
            source_type="marketplace_enrichment",
            source="amazon",
            price=79.99,
            product_name="Acme Humidifier H100",
            match_type="marketplace_api",
            confidence=0.84,
        )

        scored = score_candidate(identifiers, candidate)

        self.assertGreaterEqual(scored["confidence"], 0.6)


if __name__ == "__main__":
    unittest.main()
