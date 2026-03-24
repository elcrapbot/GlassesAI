from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from detector import detect_products, propose_crops


class DetectorFallbackTests(unittest.TestCase):
    def test_grid_fallback_keeps_same_sized_quadrants_when_no_contours(self) -> None:
        image = np.zeros((240, 320, 3), dtype=np.uint8)

        proposals = propose_crops(image, max_crops=6)

        self.assertGreaterEqual(len(proposals), 1)
        shapes = [tuple(proposal.crop.shape[:2]) for proposal in proposals]
        self.assertIn((120, 160), shapes)

    def test_detect_products_compatibility_wrapper_returns_arrays(self) -> None:
        image = np.zeros((240, 320, 3), dtype=np.uint8)

        crops = detect_products(image, max_crops=4)

        self.assertTrue(crops)
        self.assertTrue(all(hasattr(crop, "shape") for crop in crops))

    def test_contour_proposals_rank_ahead_of_fallbacks(self) -> None:
        image = np.zeros((240, 320, 3), dtype=np.uint8)
        image[70:190, 90:230] = 255

        proposals = propose_crops(image, max_crops=4)

        self.assertEqual(proposals[0].source, "contour")
        self.assertGreaterEqual(proposals[0].priority, proposals[-1].priority)

    def test_large_contour_suppresses_whole_image_duplicate(self) -> None:
        image = np.zeros((240, 320, 3), dtype=np.uint8)
        image[15:225, 20:300] = 255

        proposals = propose_crops(image, max_crops=6)

        self.assertTrue(all(proposal.source != "whole_image" for proposal in proposals))


if __name__ == "__main__":
    unittest.main()
