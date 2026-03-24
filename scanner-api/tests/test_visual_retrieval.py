from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from visual_retrieval import retrieve_visual_candidates


class VisualRetrievalTests(unittest.TestCase):
    def test_missing_reference_corpus_reports_blocker(self) -> None:
        image = np.zeros((64, 64, 3), dtype=np.uint8)

        result = retrieve_visual_candidates(
            image, crop_type="package_front_visual", quality_score=0.8
        )

        self.assertEqual(result.blocker, "reference_corpus_missing")
        self.assertEqual(result.mode, "blocked")
        self.assertEqual(result.signal_strength, 0.0)

    def test_low_quality_crop_disables_retrieval(self) -> None:
        image = np.zeros((64, 64, 3), dtype=np.uint8)

        result = retrieve_visual_candidates(
            image, crop_type="package_front_visual", quality_score=0.2
        )

        self.assertEqual(result.blocker, "low_crop_quality")
        self.assertEqual(result.mode, "disabled")


if __name__ == "__main__":
    unittest.main()
