from __future__ import annotations

from typing import Any

from runtime import cv2


def _whole_image(image: Any) -> list[Any]:
    return [image] if getattr(image, "size", 0) else []


def detect_products(
    image: Any,
    min_area_ratio: float = 0.015,
    max_crops: int = 8,
) -> list[Any]:
    if cv2 is None or image is None or not getattr(image, "size", 0):
        return _whole_image(image)

    height, width = image.shape[:2]
    image_area = height * width
    min_area = image_area * min_area_ratio

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 60, 180)

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel, iterations=2)
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return _whole_image(image)

    candidates: list[tuple[int, int, int, int, float]] = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < min_area:
            continue
        x, y, w, h = cv2.boundingRect(contour)
        if w < 40 or h < 40:
            continue
        aspect = w / max(h, 1)
        if aspect < 0.3 or aspect > 4.5:
            continue
        candidates.append((x, y, w, h, area))

    if not candidates:
        return _grid_fallback(image, max_crops=max_crops)

    candidates.sort(key=lambda item: item[4], reverse=True)
    crops: list[tuple[tuple[int, int, int, int], Any]] = []
    for x, y, w, h, _ in candidates[:max_crops]:
        pad = 12
        x1 = max(0, x - pad)
        y1 = max(0, y - pad)
        x2 = min(width, x + w + pad)
        y2 = min(height, y + h + pad)
        crop = image[y1:y2, x1:x2]
        if getattr(crop, "size", 0):
            crops.append(((x1, y1, x2 - x1, y2 - y1), crop))

    if not crops:
        return _grid_fallback(image, max_crops=max_crops)

    # If contour detection collapses into a single giant region, add smaller probes.
    if len(crops) == 1:
        _, giant = crops[0]
        if giant.shape[0] * giant.shape[1] >= image_area * 0.75:
            return _dedupe_crops(
                [
                    *crops,
                    *_indexed_grid_fallback(image, max_crops=max_crops - 1),
                ]
            )

    return _dedupe_crops(crops)


def _grid_fallback(image: Any, *, max_crops: int) -> list[Any]:
    return [crop for _, crop in _indexed_grid_fallback(image, max_crops=max_crops)]


def _indexed_grid_fallback(
    image: Any,
    *,
    max_crops: int,
) -> list[tuple[tuple[int, int, int, int], Any]]:
    if image is None or not getattr(image, "size", 0):
        return []
    height, width = image.shape[:2]
    crops: list[tuple[tuple[int, int, int, int], Any]] = [((0, 0, width, height), image)]

    # Add center-focused and quadrant probes to increase barcode hit chances.
    margin_y = max(height // 8, 1)
    margin_x = max(width // 8, 1)
    center = image[margin_y : height - margin_y, margin_x : width - margin_x]
    if getattr(center, "size", 0):
        crops.append(
            ((margin_x, margin_y, width - (margin_x * 2), height - (margin_y * 2)), center)
        )

    half_y = height // 2
    half_x = width // 2
    quadrants = [
        ((0, 0, half_x, half_y), image[0:half_y, 0:half_x]),
        ((half_x, 0, width - half_x, half_y), image[0:half_y, half_x:width]),
        ((0, half_y, half_x, height - half_y), image[half_y:height, 0:half_x]),
        (
            (half_x, half_y, width - half_x, height - half_y),
            image[half_y:height, half_x:width],
        ),
    ]
    for box, crop in quadrants:
        if getattr(crop, "size", 0):
            crops.append((box, crop))

    seen: set[tuple[int, int, int, int]] = set()
    unique: list[tuple[tuple[int, int, int, int], Any]] = []
    for box, crop in crops[: max(max_crops, 1)]:
        if box in seen:
            continue
        seen.add(box)
        unique.append((box, crop))
    return unique


def _dedupe_crops(crops: list[tuple[tuple[int, int, int, int], Any]]) -> list[Any]:
    seen: set[tuple[int, int, int, int]] = set()
    unique: list[Any] = []
    for box, crop in crops:
        if box in seen:
            continue
        seen.add(box)
        unique.append(crop)
    return unique
