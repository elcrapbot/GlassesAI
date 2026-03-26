from __future__ import annotations

from pathlib import Path

import cv2

from app.config import Settings


def keep_box(image_path: Path, box: tuple[int, int, int, int], settings: Settings) -> tuple[bool, float]:
    x, y, w, h = box
    if w < settings.min_crop_width or h < settings.min_crop_height:
        return False, 0.0
    image = cv2.imread(str(image_path))
    if image is None:
        return False, 0.0
    crop = image[y : y + h, x : x + w]
    if crop.size == 0:
        return False, 0.0
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    return blur_score >= 20.0, round(blur_score, 3)
