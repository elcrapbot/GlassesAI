from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from quality import CropQuality
from runtime import open_clip_available


@dataclass(slots=True)
class CropRoute:
    crop_type: str
    preferred_lanes: list[str]
    route_reason: str


def classify_crop_type(
    image: Any,
    *,
    quality: CropQuality,
    ocr_hint: str = "",
) -> CropRoute:
    if "glare_obscures_label" in quality.blockers:
        return CropRoute(
            "glare_case_item", ["barcode", "ocr"], "glare heuristics dominated crop routing"
        )

    if quality.quality_score < 0.35:
        return CropRoute(
            "ambiguous", ["barcode", "ocr"], "low crop quality reduced routing confidence"
        )

    if _looks_text_heavy(ocr_hint):
        return CropRoute(
            "label_text_heavy",
            ["ocr", "barcode", "visual"],
            "useful OCR text suggests label-heavy crop",
        )

    if _looks_brown_box(image):
        return CropRoute(
            "generic_brown_box", ["barcode"], "color heuristics suggest a generic brown box"
        )

    if open_clip_available:
        return CropRoute(
            "package_front_visual",
            ["barcode", "ocr", "visual"],
            "open_clip is available for visual-first routing",
        )

    return CropRoute(
        "package_front_visual",
        ["barcode", "ocr", "visual"],
        "fallback routing assumes package-front crop",
    )


def _looks_text_heavy(text: str) -> bool:
    cleaned = " ".join(text.strip().split())
    if len(cleaned) < 12:
        return False
    alpha_chars = sum(ch.isalpha() for ch in cleaned)
    return alpha_chars >= 8


def _looks_brown_box(image: Any) -> bool:
    if image is None or not getattr(image, "size", 0):
        return False
    try:
        mean_color = image.mean(axis=(0, 1))
        std_color = image.std(axis=(0, 1))
    except Exception:
        return False
    blue, green, red = [float(value) for value in mean_color]
    blue_std, green_std, red_std = [float(value) for value in std_color]
    average_std = (blue_std + green_std + red_std) / 3.0
    return (
        red > green > blue
        and 70.0 <= red <= 190.0
        and red - blue < 55
        and green - blue < 40
        and average_std < 55.0
    )
