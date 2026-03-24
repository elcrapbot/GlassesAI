from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from runtime import cv2, np


@dataclass(slots=True)
class CropQuality:
    blur_score: float
    glare_score: float
    quality_score: float
    blockers: list[str]


def assess_crop_quality(
    image: Any, *, crop_box: tuple[int, int, int, int] | None = None
) -> CropQuality:
    if cv2 is None or np is None or image is None or not getattr(image, "size", 0):
        return CropQuality(0.0, 0.0, 0.0, ["low_crop_quality"])

    blur_score = round(_laplacian_variance(image), 3)
    glare_score = round(_glare_ratio(image), 3)
    normalized_blur = min(blur_score / 300.0, 1.0)
    normalized_glare = max(0.0, min(1.0 - (glare_score / 0.3), 1.0))
    quality_score = round((normalized_blur * 0.65) + (normalized_glare * 0.35), 3)

    blockers: list[str] = []
    if blur_score < 60.0:
        blockers.append("low_crop_quality")
    if glare_score > 0.18:
        blockers.append("glare_obscures_label")
    if crop_box is not None:
        _, _, width, height = crop_box
        if width / max(height, 1) > 3.5:
            blockers.append("crop_too_wide_or_ambiguous")
    return CropQuality(
        blur_score=blur_score,
        glare_score=glare_score,
        quality_score=quality_score,
        blockers=blockers,
    )


def experiment_reduce_glare_masked(image: Any) -> Any:
    if cv2 is None or np is None or image is None or not getattr(image, "size", 0):
        return image
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, mask = cv2.threshold(gray, 245, 255, cv2.THRESH_BINARY)
    if cv2.countNonZero(mask) == 0:
        return image
    return cv2.inpaint(image, mask, 3, cv2.INPAINT_TELEA)


def _laplacian_variance(image: Any) -> float:
    assert cv2 is not None
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def _glare_ratio(image: Any) -> float:
    assert cv2 is not None
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    value_channel = hsv[:, :, 2]
    saturation_channel = hsv[:, :, 1]
    highlight_mask = ((value_channel > 245) & (saturation_channel < 35)).astype("uint8") * 255
    if cv2.countNonZero(highlight_mask) == 0:
        return 0.0
    total_pixels = max(highlight_mask.shape[0] * highlight_mask.shape[1], 1)
    return float(cv2.countNonZero(highlight_mask)) / float(total_pixels)
