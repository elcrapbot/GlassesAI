from __future__ import annotations

from pathlib import Path

import cv2


def detect_boxes(image_path: Path) -> list[tuple[int, int, int, int]]:
    image = cv2.imread(str(image_path))
    if image is None:
        return []
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    height, width = image.shape[:2]
    boxes: list[tuple[int, int, int, int]] = []
    min_area = max((width * height) // 80, 1)
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if w * h < min_area:
            continue
        boxes.append((x, y, w, h))
    if boxes:
        boxes.sort(key=lambda item: item[2] * item[3], reverse=True)
        return boxes
    return _grid_fallback(width=width, height=height)


def _grid_fallback(*, width: int, height: int) -> list[tuple[int, int, int, int]]:
    half_w = max(width // 2, 1)
    half_h = max(height // 2, 1)
    return [
        (0, 0, half_w, half_h),
        (half_w // 2, 0, half_w, half_h),
        (0, half_h // 2, half_w, half_h),
        (half_w // 2, half_h // 2, half_w, half_h),
    ]
