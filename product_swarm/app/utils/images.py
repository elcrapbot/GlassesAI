from __future__ import annotations

from io import BytesIO
from pathlib import Path
from urllib import request

import cv2
import imagehash
from PIL import Image


def file_phash(path: Path) -> str:
    try:
        return str(imagehash.phash(Image.open(path)))
    except Exception:
        return ""


def phash_distance(first: str, second: str) -> int:
    if not first or not second:
        return 64
    try:
        return imagehash.hex_to_hash(first) - imagehash.hex_to_hash(second)
    except Exception:
        return 64


def save_crop_image(source_image: Path, box: tuple[int, int, int, int], output_path: Path) -> tuple[int, int]:
    image = cv2.imread(str(source_image))
    if image is None:
        return 0, 0
    x, y, w, h = box
    crop = image[y : y + h, x : x + w]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(output_path), crop)
    return w, h


def dominant_colors(path: Path) -> list[str]:
    image = cv2.imread(str(path))
    if image is None:
        return []
    mean = image.mean(axis=(0, 1))
    blue, green, red = [float(value) for value in mean]
    colors: list[str] = []
    if red > green + 10 and red > blue + 10:
        colors.append("red")
    if green > red + 10 and green > blue + 10:
        colors.append("green")
    if blue > red + 10 and blue > green + 10:
        colors.append("blue")
    if max(red, green, blue) < 90:
        colors.append("dark")
    if min(red, green, blue) > 180:
        colors.append("light")
    return colors[:3]


def compare_images_by_url(crop_path: str, image_url: str) -> float:
    try:
        with request.urlopen(image_url, timeout=10.0) as response:
            remote_bytes = response.read()
        local_hash = imagehash.phash(Image.open(crop_path))
        remote_hash = imagehash.phash(Image.open(BytesIO(remote_bytes)))
        distance = local_hash - remote_hash
        return round(max(0.0, 1.0 - (distance / 64.0)), 3)
    except Exception:
        return 0.0
