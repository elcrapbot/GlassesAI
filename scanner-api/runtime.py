from __future__ import annotations

import importlib
import importlib.util
from typing import Any


def _optional_import(module_name: str) -> Any | None:
    try:
        return importlib.import_module(module_name)
    except Exception:
        return None


def _module_available(module_name: str) -> bool:
    try:
        return importlib.util.find_spec(module_name) is not None
    except Exception:
        return False


cv2 = _optional_import("cv2")
np = _optional_import("numpy")
pyzbar = _optional_import("pyzbar")
zxingcpp = _optional_import("zxingcpp")
opencv_available = cv2 is not None
numpy_available = np is not None
pyzbar_available = pyzbar is not None
zxingcpp_available = zxingcpp is not None
easyocr_available = _module_available("easyocr")
open_clip_available = _module_available("open_clip")
faiss_available = _module_available("faiss")
paddleocr_available = _module_available("paddleocr")


def dependency_report() -> dict[str, bool]:
    return {
        "opencv": opencv_available,
        "numpy": numpy_available,
        "pyzbar": pyzbar_available,
        "zxingcpp": zxingcpp_available,
        "easyocr": easyocr_available,
        "open_clip": open_clip_available,
        "faiss": faiss_available,
        "paddleocr": paddleocr_available,
    }


def decode_image_bytes(raw: bytes) -> Any | None:
    if not opencv_available or not numpy_available:
        return None
    assert cv2 is not None
    assert np is not None
    return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
