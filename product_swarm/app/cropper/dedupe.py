from __future__ import annotations

from app.config import Settings
from app.models import CropRecord
from app.utils.images import phash_distance


def dedupe_crops(crops: list[CropRecord], settings: Settings) -> list[CropRecord]:
    kept: list[CropRecord] = []
    for crop in crops:
        duplicate = False
        for existing in kept:
            if phash_distance(crop.phash, existing.phash) <= settings.phash_distance_threshold:
                duplicate = True
                break
        if not duplicate:
            kept.append(crop)
    return kept[: settings.max_crops_per_image]
