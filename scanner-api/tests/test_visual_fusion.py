from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from visual_fusion import compute_visual_support, tokenize


class VisualFusionTests(unittest.TestCase):
    def test_tokenize_normalizes_and_removes_short_tokens(self) -> None:
        self.assertEqual(tokenize("ACME, Item 12 oz!"), ["acme", "item"])

    def test_visual_support_requires_agreement_for_candidate(self) -> None:
        result = compute_visual_support(
            {
                "top_match": "Acme Tomato Soup",
                "rank_score": 0.85,
                "matches": [{"title": "Acme Tomato Soup", "rank": 1, "rank_score": 0.85}],
            },
            ["acme", "tomato", "soup"],
            0,
        )

        self.assertEqual(result["visual_status"], "STRONG_CANDIDATE")
        self.assertGreaterEqual(float(result["support_score"]), 0.95)
        self.assertEqual(result["agreement_tokens"], ["acme", "soup", "tomato"])

    def test_visual_only_match_is_category_only(self) -> None:
        result = compute_visual_support(
            {
                "top_match": "Acme Tomato Soup",
                "rank_score": 0.85,
                "matches": [{"title": "Acme Tomato Soup", "rank": 1, "rank_score": 0.85}],
            },
            [],
            0,
        )

        self.assertEqual(result["visual_status"], "CATEGORY_ONLY")
        self.assertEqual(result["agreement_tokens"], [])


if __name__ == "__main__":
    unittest.main()
