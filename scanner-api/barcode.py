from __future__ import annotations

import re
from typing import Any

try:
    from pyzbar import pyzbar  # type: ignore[import-untyped]
except Exception:
    pyzbar = None

try:
    import zxingcpp  # type: ignore[import-not-found]
except Exception:
    zxingcpp = None

from runtime import cv2


def extract_barcode_details(image: Any) -> dict[str, object]:
    if image is None or cv2 is None:
        return {"value": None, "source": None}

    variants = _barcode_variants(image)

    if pyzbar is not None:
        for label, variant in variants:
            try:
                gray = cv2.cvtColor(variant, cv2.COLOR_BGR2GRAY)
                results = pyzbar.decode(gray)
                if results:
                    value = _normalize_barcode_value(results[0].data.decode("utf-8"))
                    return {
                        "value": value,
                        "source": f"pyzbar:{label}",
                    }
            except Exception:
                pass

    if zxingcpp is not None:
        for label, variant in variants:
            try:
                results = zxingcpp.read_barcodes(variant)
                if results:
                    value = _normalize_barcode_value(results[0].text)
                    return {
                        "value": value,
                        "source": f"zxingcpp:{label}",
                    }
            except Exception:
                pass

    if hasattr(cv2, "barcode_BarcodeDetector"):
        try:
            detector = cv2.barcode_BarcodeDetector()
            ok, decoded_info, _, _ = detector.detectAndDecode(image)
            if ok and decoded_info:
                value = (
                    decoded_info[0]
                    if isinstance(decoded_info, (list, tuple))
                    else decoded_info
                )
                if isinstance(value, str) and value:
                    normalized = _normalize_barcode_value(value)
                    return {"value": normalized, "source": "opencv_barcode"}
        except Exception:
            pass

    return {"value": None, "source": None}


def extract_barcode(image: Any) -> str | None:
    value = extract_barcode_details(image)["value"]
    return value if isinstance(value, str) else None


def _barcode_variants(image: Any) -> list[tuple[str, Any]]:
    assert cv2 is not None
    variants: list[tuple[str, Any]] = [("original", image)]

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    variants.append(("gray", cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)))

    equalized = cv2.equalizeHist(gray)
    variants.append(("equalized", cv2.cvtColor(equalized, cv2.COLOR_GRAY2BGR)))

    binary = cv2.adaptiveThreshold(
        gray,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        11,
    )
    variants.append(("adaptive", cv2.cvtColor(binary, cv2.COLOR_GRAY2BGR)))

    rotated = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
    variants.append(("rot90", rotated))

    return variants


def _normalize_barcode_value(value: str) -> str:
    text = value.strip()
    match = re.fullmatch(r"\(01\)(\d{14})", text)
    if match:
        return match.group(1)
    return text
