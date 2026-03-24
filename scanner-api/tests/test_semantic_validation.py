from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

VALIDATOR_PATH = (
    Path(__file__).resolve().parents[2] / ".ai" / "bin" / "validate_multi_item_crop_semantics.py"
)
SPEC = importlib.util.spec_from_file_location("validate_multi_item_crop_semantics", VALIDATOR_PATH)
assert SPEC is not None
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class SemanticValidationTests(unittest.TestCase):
    def test_stage_a_fails_on_semantically_empty_crop(self) -> None:
        payload = {
            "crops": [
                {
                    "ocr_text": "",
                    "upc": None,
                    "visual_signal_strength": 0.0,
                    "quality_blockers": [],
                    "candidate_matches": [],
                    "retrieval_failure_reason": "reference_corpus_missing",
                    "decision": {
                        "action": "skip",
                        "evidence": ["retrieval blocker: reference_corpus_missing"],
                    },
                }
            ],
            "decisions": [
                {"action": "skip", "evidence": ["retrieval blocker: reference_corpus_missing"]}
            ],
        }

        outcome = MODULE.evaluate_payload(payload)

        self.assertFalse(outcome["passed"])
        self.assertEqual(outcome["stage_reached"], "stage_a_meaningful_extraction_failed")

    def test_stage_b_requires_candidates_or_specific_reason(self) -> None:
        payload = {
            "crops": [
                {
                    "ocr_text": "fixture item",
                    "upc": None,
                    "visual_signal_strength": 0.0,
                    "quality_blockers": [],
                    "candidate_matches": [],
                    "retrieval_failure_reason": "",
                    "decision": {
                        "action": "skip",
                        "evidence": ["skip because no retrieval path succeeded"],
                    },
                }
            ],
            "decisions": [
                {"action": "skip", "evidence": ["skip because no retrieval path succeeded"]}
            ],
        }

        outcome = MODULE.evaluate_payload(payload)

        self.assertFalse(outcome["passed"])
        self.assertEqual(outcome["stage_reached"], "stage_b_candidate_retrieval_failed")

    def test_stage_c_passes_for_evidence_backed_possible(self) -> None:
        payload = {
            "crops": [
                {
                    "ocr_text": "fixture item",
                    "upc": "1588913761141",
                    "visual_signal_strength": 0.0,
                    "quality_blockers": [],
                    "candidate_matches": [{"product_name": "Fixture Item"}],
                    "retrieval_failure_reason": None,
                    "decision_evidence": ["barcode matched identifier 1588913761141"],
                    "decision": {
                        "action": "possible",
                        "evidence": ["barcode matched identifier 1588913761141"],
                    },
                }
            ],
            "decisions": [
                {"action": "possible", "evidence": ["barcode matched identifier 1588913761141"]}
            ],
        }

        outcome = MODULE.evaluate_payload(payload)

        self.assertTrue(outcome["passed"])
        self.assertEqual(outcome["stage_reached"], "stage_c_evidence_backed_decision_passed")


if __name__ == "__main__":
    unittest.main()
