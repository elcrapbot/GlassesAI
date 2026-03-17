from __future__ import annotations

import importlib
from typing import Any


def _optional_import(module_name: str) -> Any | None:
    try:
        return importlib.import_module(module_name)
    except Exception:
        return None

cv2 = _optional_import("cv2")
np = _optional_import("numpy")
pyzbar = _optional_import("pyzbar")
zxingcpp = _optional_import("zxingcpp")
easyocr = _optional_import("easyocr")
opencv_available = cv2 is not None
numpy_available = np is not None
pyzbar_available = pyzbar is not None
zxingcpp_available = zxingcpp is not None
easyocr_available = easyocr is not None


def dependency_report() -> dict[str, bool]:
    return {
        "opencv": opencv_available,
        "numpy": numpy_available,
        "pyzbar": pyzbar_available,
        "zxingcpp": zxingcpp_available,
        "easyocr": easyocr_available,
    }


def decode_image_bytes(raw: bytes) -> Any | None:
    if not opencv_available or not numpy_available:
        return None
    assert cv2 is not None
    assert np is not None
    return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
