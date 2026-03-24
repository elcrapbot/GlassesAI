from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ocr_extractor import (
    extract_brand_model,
    extract_identifier_phrase,
    extract_keywords,
    is_useful_ocr_text,
    normalize_ocr_text,
)


class OcrExtractorTests(unittest.TestCase):
    def test_extract_brand_and_model_from_plain_packaging_text(self) -> None:
        brand, model = extract_brand_model("Acme Humidifier H100")

        self.assertEqual(brand, "Acme")
        self.assertEqual(model, "H100")

    def test_extract_model_from_labeled_text(self) -> None:
        brand, model = extract_brand_model("Acme premium filter model XR-200")

        self.assertEqual(brand, "Acme")
        self.assertEqual(model, "XR-200")

    def test_extract_brand_model_ignores_junk_noise(self) -> None:
        brand, model = extract_brand_model("item label premium new")

        self.assertIsNone(brand)
        self.assertIsNone(model)

    def test_extract_brand_model_does_not_promote_numeric_only_model(self) -> None:
        brand, model = extract_brand_model("Acme 123456")

        self.assertEqual(brand, "Acme")
        self.assertIsNone(model)

    def test_is_useful_ocr_text_rejects_repeated_noise(self) -> None:
        self.assertFalse(is_useful_ocr_text("aaaaaa"))

    def test_is_useful_ocr_text_accepts_numeric_identifier_strings(self) -> None:
        self.assertTrue(is_useful_ocr_text("123456789012"))

    def test_normalize_ocr_text_collapses_adjacent_duplicates(self) -> None:
        self.assertEqual(normalize_ocr_text("Acme   Acme   H100"), "Acme H100")

    def test_extract_identifier_phrase_prefers_brand_model_then_keywords(self) -> None:
        phrase = extract_identifier_phrase(
            "Acme H100 replacement filter pack", brand="Acme", model="H100"
        )

        self.assertEqual(phrase, "Acme H100 replacement filter")

    def test_extract_keywords_filters_noise(self) -> None:
        self.assertEqual(
            extract_keywords("item premium Acme filter model H100"), ["Acme", "filter", "H100"]
        )


if __name__ == "__main__":
    unittest.main()
