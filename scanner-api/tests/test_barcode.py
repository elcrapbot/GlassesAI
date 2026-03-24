from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from barcode import extract_barcode_candidate_regions, extract_barcode_details
from glare import deskew, reduce_glare
from runtime import decode_image_bytes


class BarcodeRecoveryTests(unittest.TestCase):
    def test_img_3810_barcode_pipeline_recovers_identifier(self) -> None:
        image_path = Path(__file__).resolve().parents[2] / "Test Photos" / "IMG_3810.jpg"
        image = deskew(reduce_glare(decode_image_bytes(image_path.read_bytes())))

        whole_image_result = extract_barcode_details(image)
        regions = extract_barcode_candidate_regions(image)
        decoded_values = []
        if whole_image_result["value"]:
            decoded_values.append(str(whole_image_result["value"]))
        for _, crop in regions:
            result = extract_barcode_details(crop)
            if result["value"]:
                decoded_values.append(str(result["value"]))

        self.assertIn("6428814613720", decoded_values)


if __name__ == "__main__":
    unittest.main()
