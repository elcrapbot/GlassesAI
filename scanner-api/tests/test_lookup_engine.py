from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lookup_engine import parallel_lookup


class LookupEngineTests(unittest.TestCase):
    def test_text_lookup_can_match_local_catalog_without_barcode(self) -> None:
        catalog = [
            {
                "product_name": "Acme Humidifier H100",
                "price": 79.0,
                "source": "local_catalog",
            }
        ]
        with patch("lookup_engine.get_local_catalog", return_value=catalog):
            results = asyncio.run(
                parallel_lookup(
                    {
                        "upc": None,
                        "brand": "Acme",
                        "model": "H100",
                        "ocr_text": "Acme humidifier H100",
                    }
                )
            )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].match_type, "catalog_text_match")
        self.assertEqual(results[0].product_name, "Acme Humidifier H100")

    def test_text_lookup_requires_meaningful_overlap(self) -> None:
        catalog = [
            {"product_name": "Acme Humidifier H100", "price": 79.0, "source": "local_catalog"}
        ]
        with patch("lookup_engine.get_local_catalog", return_value=catalog):
            results = asyncio.run(
                parallel_lookup(
                    {
                        "upc": None,
                        "brand": None,
                        "model": None,
                        "ocr_text": "mystery toaster",
                    }
                )
            )

        self.assertEqual(results, [])


if __name__ == "__main__":
    unittest.main()
