from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from runtime import cv2

ImageArray = Any


@dataclass(slots=True)
class CropProposal:
    box: tuple[int, int, int, int]
    crop: ImageArray
    source: str
    priority: float


def propose_crops(
    image: Any,
    min_area_ratio: float = 0.015,
    max_crops: int = 8,
) -> list[CropProposal]:
    if cv2 is None or image is None or not getattr(image, "size", 0):
        return _whole_image_proposals(image)

    height, width = image.shape[:2]
    image_area = max(height * width, 1)
    min_area = image_area * min_area_ratio

    contour_proposals = _contour_proposals(image, min_area=min_area, image_area=image_area)
    fallback_proposals: list[CropProposal] = []
    whole_image = _whole_image_proposals(image)

    proposals = list(contour_proposals)
    has_large_contour = any(
        _coverage_ratio(proposal.box, image_area=image_area) >= 0.55
        for proposal in contour_proposals
    )
    if not contour_proposals or (len(contour_proposals) == 1 and has_large_contour):
        fallback_proposals = _grid_fallback_proposals(image, max_crops=max_crops)
        proposals.extend(fallback_proposals)
    if not has_large_contour:
        proposals.extend(whole_image)

    proposals = _filter_redundant_large_proposals(proposals, image_area=image_area)
    proposals.sort(key=lambda item: item.priority, reverse=True)
    unique = _dedupe_proposals(proposals)
    return unique[: max(max_crops, 1)]


def detect_products(
    image: Any,
    min_area_ratio: float = 0.015,
    max_crops: int = 8,
) -> list[ImageArray]:
    return [
        proposal.crop
        for proposal in propose_crops(image, min_area_ratio=min_area_ratio, max_crops=max_crops)
    ]


def _whole_image_proposals(image: ImageArray) -> list[CropProposal]:
    if image is None or not getattr(image, "size", 0):
        return []
    height, width = image.shape[:2]
    return [
        CropProposal(
            box=(0, 0, width, height),
            crop=image,
            source="whole_image",
            priority=0.05,
        )
    ]


def _contour_proposals(
    image: ImageArray, *, min_area: float, image_area: int
) -> list[CropProposal]:
    assert cv2 is not None
    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 60, 180)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel, iterations=2)
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    proposals: list[CropProposal] = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < min_area:
            continue
        x, y, w, h = cv2.boundingRect(contour)
        if w < 40 or h < 40:
            continue
        aspect = w / max(h, 1)
        if aspect < 0.2 or aspect > 5.0:
            continue
        pad = 12
        x1 = max(0, x - pad)
        y1 = max(0, y - pad)
        x2 = min(width, x + w + pad)
        y2 = min(height, y + h + pad)
        crop = image[y1:y2, x1:x2]
        if not getattr(crop, "size", 0):
            continue
        center_x = x1 + ((x2 - x1) / 2.0)
        center_y = y1 + ((y2 - y1) / 2.0)
        center_distance = abs(center_x - (width / 2.0)) + abs(center_y - (height / 2.0))
        center_bonus = 1.0 - min(center_distance / max(width + height, 1), 1.0)
        area_ratio = area / image_area
        edge_density = _edge_density(crop)
        aspect_bonus = 1.0 - min(abs(1.2 - aspect) / 4.0, 1.0)
        priority = (
            (area_ratio * 0.55)
            + (center_bonus * 0.2)
            + (edge_density * 0.15)
            + (aspect_bonus * 0.1)
        )
        proposals.append(
            CropProposal(
                box=(x1, y1, x2 - x1, y2 - y1),
                crop=crop,
                source="contour",
                priority=round(priority, 4),
            )
        )
    return proposals


def _grid_fallback_proposals(image: Any, *, max_crops: int) -> list[CropProposal]:
    if image is None or not getattr(image, "size", 0):
        return []
    height, width = image.shape[:2]
    crops: list[CropProposal] = []

    margin_y = max(height // 8, 1)
    margin_x = max(width // 8, 1)
    center = image[margin_y : height - margin_y, margin_x : width - margin_x]
    if getattr(center, "size", 0):
        crops.append(
            CropProposal(
                box=(margin_x, margin_y, width - (margin_x * 2), height - (margin_y * 2)),
                crop=center,
                source="fallback_center",
                priority=0.18,
            )
        )

    half_y = height // 2
    half_x = width // 2
    quadrants = [
        ((0, 0, half_x, half_y), image[0:half_y, 0:half_x]),
        ((half_x, 0, width - half_x, half_y), image[0:half_y, half_x:width]),
        ((0, half_y, half_x, height - half_y), image[half_y:height, 0:half_x]),
        ((half_x, half_y, width - half_x, height - half_y), image[half_y:height, half_x:width]),
    ]
    for index, (box, crop) in enumerate(quadrants):
        if getattr(crop, "size", 0):
            crops.append(
                CropProposal(
                    box=box,
                    crop=crop,
                    source=f"fallback_quadrant_{index}",
                    priority=max(0.0, 0.14 - (index * 0.005)),
                )
            )
    return crops[: max(max_crops, 1)]


def _grid_fallback(image: ImageArray, max_crops: int = 8) -> list[ImageArray]:
    return [proposal.crop for proposal in _grid_fallback_proposals(image, max_crops=max_crops)]


def _dedupe_proposals(proposals: list[CropProposal]) -> list[CropProposal]:
    unique: list[CropProposal] = []
    for proposal in proposals:
        if any(_proposals_overlap(existing, proposal) for existing in unique):
            continue
        unique.append(proposal)
    return unique


def _filter_redundant_large_proposals(
    proposals: list[CropProposal], *, image_area: int
) -> list[CropProposal]:
    if not proposals:
        return proposals
    filtered: list[CropProposal] = []
    has_strong_non_whole = any(
        proposal.source != "whole_image"
        and _coverage_ratio(proposal.box, image_area=image_area) <= 0.92
        for proposal in proposals
    )
    for proposal in proposals:
        coverage = _coverage_ratio(proposal.box, image_area=image_area)
        if proposal.source == "whole_image" and has_strong_non_whole:
            continue
        if proposal.source.startswith("fallback_") and coverage >= 0.7:
            contour_cover = any(
                existing.source == "contour" and _iou(existing.box, proposal.box) >= 0.55
                for existing in proposals
            )
            if contour_cover:
                continue
        filtered.append(proposal)
    return filtered


def _coverage_ratio(box: tuple[int, int, int, int], *, image_area: int) -> float:
    _, _, w, h = box
    return (w * h) / max(image_area, 1)


def _edge_density(crop: Any) -> float:
    assert cv2 is not None
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 60, 180)
    nonzero = cv2.countNonZero(edges)
    total = max(edges.shape[0] * edges.shape[1], 1)
    return min(nonzero / total, 1.0)


def _proposals_overlap(left: CropProposal, right: CropProposal) -> bool:
    if left.box == right.box:
        return True
    iou = _iou(left.box, right.box)
    if iou >= 0.65:
        return True
    smaller = min(_box_area(left.box), _box_area(right.box))
    if smaller <= 0:
        return False
    return (_intersection_area(left.box, right.box) / smaller) >= 0.85


def _box_area(box: tuple[int, int, int, int]) -> int:
    _, _, w, h = box
    return max(w, 0) * max(h, 0)


def _intersection_area(left: tuple[int, int, int, int], right: tuple[int, int, int, int]) -> int:
    lx, ly, lw, lh = left
    rx, ry, rw, rh = right
    x1 = max(lx, rx)
    y1 = max(ly, ry)
    x2 = min(lx + lw, rx + rw)
    y2 = min(ly + lh, ry + rh)
    if x2 <= x1 or y2 <= y1:
        return 0
    return (x2 - x1) * (y2 - y1)


def _iou(left: tuple[int, int, int, int], right: tuple[int, int, int, int]) -> float:
    intersection = _intersection_area(left, right)
    union = _box_area(left) + _box_area(right) - intersection
    if union <= 0:
        return 0.0
    return intersection / union
