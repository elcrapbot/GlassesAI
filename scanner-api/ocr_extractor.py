from __future__ import annotations

import importlib
from typing import Any, cast

try:
    EASYOCR: Any | None = importlib.import_module("easyocr")
except Exception:
    EASYOCR = None

READER: Any | bool | None = None


def extract_identifiers(image) -> dict[str, object]:
    height, width = image.shape[:2]
    global READER
    if EASYOCR is not None and READER is None:
        try:
            READER = EASYOCR.Reader(["en"], gpu=False)
        except Exception:
            READER = False

    if READER not in (None, False) and hasattr(READER, "readtext"):
        try:
            reader = cast(Any, READER)
            results: list[Any] = reader.readtext(image)
            text = " ".join(item[1] for item in results if len(item) > 1)
            confidence = 0.0
            if results:
                confidence = sum(float(item[2]) for item in results if len(item) > 2) / len(results)
            return {
                "brand": None,
                "model": None,
                "ocr_confidence": round(confidence, 3),
                "ocr_text": text,
                "image_width": int(width),
                "image_height": int(height),
            }
        except Exception:
            pass

    return {
        "brand": None,
        "model": None,
        "ocr_confidence": 0.0,
        "ocr_text": "",
        "image_width": int(width),
        "image_height": int(height),
    }
