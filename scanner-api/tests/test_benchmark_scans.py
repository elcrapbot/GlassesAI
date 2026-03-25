from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from benchmark_scans import (
    aggregate_rows,
    build_artifact_name,
    classify_failure,
    discover_images,
    render_summary_tsv,
    summarize_result,
)


class BenchmarkScansTests(unittest.TestCase):
    def test_summarize_result_collects_scan_signals(self) -> None:
        result = {
            "summary_speech": "Possible hit.",
            "decisions": [{"action": "possible"}],
            "meta": {
                "error": None,
                "crop_count": 2,
                "searched_item_count": 1,
                "configured_search_limit": 2,
                "marketplace_search_eligible_count": 1,
                "retrieval_mode": "live",
                "semantic_stage_reached": "stage_c_evidence_backed_decision_passed",
                "semantic_passed": True,
            },
            "crops": [
                {
                    "ocr_text": "Acme Humidifier",
                    "upc": "123456789012",
                    "brand": "Acme",
                    "model": "H100",
                    "identifier_phrase": "Acme H100 Humidifier",
                    "retailer_lookup": {"attempted": True, "top_match": {"provider": "amazon"}},
                    "best_visual_candidate": {"product_name": "Acme Humidifier"},
                    "retrieval_failure_reason": None,
                },
                {
                    "ocr_text": "",
                    "upc": None,
                    "brand": None,
                    "model": None,
                    "identifier_phrase": None,
                    "retailer_lookup": {"attempted": False, "top_match": None},
                    "best_visual_candidate": None,
                    "retrieval_failure_reason": "reference_corpus_missing",
                },
            ],
        }

        row = summarize_result(Path("fixture.jpg"), result)

        self.assertEqual(row["filename"], "fixture.jpg")
        self.assertEqual(row["barcode_hits"], 1)
        self.assertEqual(row["useful_ocr_crops"], 1)
        self.assertEqual(row["marketplace_attempts"], 1)
        self.assertEqual(row["marketplace_hits"], 1)
        self.assertEqual(row["visual_candidate_crops"], 1)
        self.assertEqual(row["useful_identifier_crops"], 1)
        self.assertEqual(row["top_retrieval_blocker"], "reference_corpus_missing")
        self.assertEqual(row["top_action"], "possible")
        self.assertEqual(row["failure_class"], "resolved")

    def test_aggregate_rows_counts_key_outcomes(self) -> None:
        totals = aggregate_rows(
            [
                {
                    "error": None,
                    "semantic_passed": True,
                    "barcode_hits": 1,
                    "useful_ocr_crops": 1,
                    "marketplace_attempts": 1,
                    "marketplace_hits": 1,
                    "visual_candidate_crops": 0,
                    "useful_identifier_crops": 1,
                    "top_action": "possible",
                },
                {
                    "error": "decode_failed",
                    "semantic_passed": False,
                    "barcode_hits": 0,
                    "useful_ocr_crops": 0,
                    "marketplace_attempts": 0,
                    "marketplace_hits": 0,
                    "visual_candidate_crops": 1,
                    "useful_identifier_crops": 0,
                    "top_action": "skip",
                },
            ]
        )

        self.assertEqual(totals["image_count"], 2)
        self.assertEqual(totals["error_count"], 1)
        self.assertEqual(totals["semantic_pass_count"], 1)
        self.assertEqual(totals["images_with_marketplace_hit"], 1)
        self.assertEqual(totals["images_with_visual_candidate"], 1)
        self.assertEqual(totals["images_with_useful_identifier"], 1)
        self.assertEqual(totals["top_action_possible_count"], 1)
        self.assertEqual(totals["top_action_skip_count"], 1)
        self.assertEqual(totals["failure_class_counts"]["resolved"], 1)
        self.assertEqual(totals["failure_class_counts"]["runtime_gap"], 1)

    def test_render_summary_tsv_contains_header_and_row(self) -> None:
        rendered = render_summary_tsv(
            [
                {
                    "filename": "fixture.jpg",
                    "error": None,
                    "crop_count": 1,
                    "searched_item_count": 0,
                    "configured_search_limit": 1,
                    "marketplace_search_eligible_count": 0,
                    "retrieval_mode": "blocked",
                    "semantic_stage_reached": "stage_a_meaningful_extraction_failed",
                    "semantic_passed": False,
                    "top_action": "skip",
                    "useful_ocr_crops": 0,
                    "barcode_hits": 0,
                    "brand_hits": 0,
                    "model_hits": 0,
                    "marketplace_attempts": 0,
                    "marketplace_hits": 0,
                    "visual_candidate_crops": 0,
                    "summary_speech": "Skip.",
                }
            ]
        )

        self.assertIn("filename\terror\tcrop_count", rendered)
        self.assertIn("fixture.jpg", rendered)

    def test_discover_images_filters_supported_suffixes(self) -> None:
        images = discover_images(Path(__file__).resolve().parents[2] / "Test Photos")

        self.assertTrue(images)
        self.assertTrue(
            all(
                path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp", ".bmp"} for path in images
            )
        )

    def test_classify_failure_detects_barcode_ocr_gap(self) -> None:
        failure_class = classify_failure(
            {
                "error": None,
                "top_action": "skip",
                "barcode_hits": 0,
                "useful_ocr_crops": 0,
                "brand_hits": 0,
                "model_hits": 0,
                "marketplace_attempts": 0,
                "retrieval_mode": "blocked",
            }
        )
        self.assertEqual(failure_class, "barcode_ocr_gap")

    def test_build_artifact_name_avoids_duplicate_stem_collisions(self) -> None:
        root = Path("/fixtures")
        first = build_artifact_name(root / "foo.jpg", input_root=root)
        second = build_artifact_name(root / "nested" / "foo.png", input_root=root)

        self.assertNotEqual(first, second)
        self.assertEqual(first, "foo_jpg")
        self.assertEqual(second, "nested__foo_png")


if __name__ == "__main__":
    unittest.main()
