from __future__ import annotations

import unittest

import numpy as np

from detector import _grid_fallback


class DetectorFallbackTests(unittest.TestCase):
    def test_grid_fallback_keeps_same_sized_quadrants(self) -> None:
        image = np.zeros((240, 320, 3), dtype=np.uint8)

        crops = _grid_fallback(image, max_crops=6)

        self.assertEqual(len(crops), 6)
        shapes = [tuple(crop.shape[:2]) for crop in crops]
        quadrant_shape_count = shapes.count((120, 160))
        self.assertEqual(quadrant_shape_count, 4)

    def test_grid_fallback_returns_unique_crop_regions(self) -> None:
        image = np.zeros((240, 320, 3), dtype=np.uint8)

        crops = _grid_fallback(image, max_crops=6)

        signatures = {
            (
                crop.shape[0],
                crop.shape[1],
                crop.strides[0],
                crop.strides[1],
                int(crop.__array_interface__["data"][0]),
            )
            for crop in crops
        }
        self.assertEqual(len(signatures), len(crops))


if __name__ == "__main__":
    unittest.main()
