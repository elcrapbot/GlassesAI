from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from decision import make_decision


class DecisionTests(unittest.TestCase):
    def test_marketplace_only_candidate_does_not_become_hit_without_corroboration(self) -> None:
        decision = asyncio.run(
            make_decision(
                {
                    "confidence": 0.91,
                    "estimated_value": 80.0,
                    "product_name": "Acme Humidifier",
                    "source_type": "marketplace_enrichment",
                    "match_type": "marketplace_api",
                },
                price_results=[{"source": "amazon"}],
                identifiers={
                    "upc": None,
                    "crop_quality_score": 0.8,
                    "visual_signal_strength": 0.7,
                    "visual_support_score": 0.0,
                    "visual_support_status": "NONE",
                    "visual_agreement_count": 0,
                    "ocr_text": "",
                    "quality_blockers": [],
                    "decision_evidence": ["candidate Acme Humidifier scored confidence 0.91"],
                },
            )
        )
        self.assertEqual(decision["action"], "skip")
        self.assertIn("marketplace-only evidence", " ".join(decision["evidence"]))

    def test_ambiguous_crop_skips_without_barcode(self) -> None:
        decision = asyncio.run(
            make_decision(
                {
                    "confidence": 0.72,
                    "estimated_value": 90.0,
                    "product_name": "Acme Humidifier",
                    "source_type": "marketplace_enrichment",
                    "match_type": "marketplace_api",
                },
                price_results=[{"source": "amazon"}],
                identifiers={
                    "upc": None,
                    "crop_quality_score": 0.6,
                    "visual_signal_strength": 0.4,
                    "visual_support_score": 0.0,
                    "visual_support_status": "NONE",
                    "visual_agreement_count": 0,
                    "ocr_text": "Acme",
                    "quality_blockers": ["crop_too_wide_or_ambiguous"],
                    "decision_evidence": ["quality blockers: crop_too_wide_or_ambiguous"],
                },
            )
        )

        self.assertEqual(decision["action"], "skip")
        self.assertIn("crop", " ".join(decision["evidence"]))

    def test_named_candidate_is_not_required_for_barcode_corroborated_hit(self) -> None:
        decision = asyncio.run(
            make_decision(
                {
                    "confidence": 0.9,
                    "estimated_value": 90.0,
                    "product_name": None,
                    "source_type": "lookup",
                    "match_type": "exact_barcode",
                },
                price_results=[{"source": "local_catalog"}],
                identifiers={
                    "upc": "123456789012",
                    "crop_quality_score": 0.9,
                    "visual_signal_strength": 0.0,
                    "visual_support_score": 0.0,
                    "visual_support_status": "NONE",
                    "visual_agreement_count": 0,
                    "ocr_text": "",
                    "quality_blockers": [],
                    "decision_evidence": ["barcode matched identifier 123456789012"],
                    "model": None,
                },
            )
        )

        self.assertEqual(decision["action"], "hit")


if __name__ == "__main__":
    unittest.main()
