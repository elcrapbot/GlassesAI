from __future__ import annotations

from pathlib import Path

import pytesseract

from app.models import CropEvidence, CropRecord
from app.utils.images import dominant_colors, file_phash
from app.utils.text import (
    clean_ocr_text,
    evidence_quality_score,
    extract_brand_guess,
    extract_keywords,
    extract_model_fragments,
    normalize_text,
    product_type_hint,
)


def build_evidence(crop: CropRecord) -> CropEvidence:
    image_path = Path(crop.image_path)
    notes: list[str] = []
    ocr_text = ""
    ocr_confidence = 0.0
    try:
        raw_data = pytesseract.image_to_data(str(image_path), output_type=pytesseract.Output.DICT)
        tokens = [token.strip() for token in raw_data.get("text", []) if token and token.strip()]
        ocr_text = clean_ocr_text(normalize_text(" ".join(tokens)))
        scores = []
        for value in raw_data.get("conf", []):
            try:
                numeric = float(value)
            except (TypeError, ValueError):
                continue
            if numeric >= 0:
                scores.append(numeric / 100.0)
        if scores:
            ocr_confidence = round(sum(scores) / len(scores), 3)
    except Exception as exc:
        notes.append(f"ocr_unavailable:{type(exc).__name__}")
    model_fragments = extract_model_fragments(ocr_text)
    brand_guess = extract_brand_guess(ocr_text)
    quality_score = evidence_quality_score(
        ocr_text=ocr_text,
        ocr_confidence=ocr_confidence,
        brand_guess=brand_guess,
        model_fragments=model_fragments,
    )
    colors = dominant_colors(image_path)
    category_hint = _category_hint(ocr_text=ocr_text, width=crop.width, height=crop.height)
    visual_caption = _visual_caption(brand_guess=brand_guess, colors=colors, category_hint=category_hint)
    keywords = extract_keywords(ocr_text)
    if keywords:
        notes.append(f"keywords:{','.join(keywords[:5])}")
    notes.append(f"evidence_quality:{quality_score:.3f}")
    return CropEvidence(
        crop_id=crop.crop_id,
        ocr_text=ocr_text,
        ocr_confidence=ocr_confidence,
        model_fragments=model_fragments,
        brand_guess=brand_guess,
        visual_caption=visual_caption,
        colors=colors,
        category_hint=category_hint,
        phash=file_phash(image_path),
        notes=notes,
    )


def _category_hint(*, ocr_text: str, width: int, height: int) -> str | None:
    lowered = ocr_text.lower()
    mapping = {
        "filter": "replacement filter",
        "shampoo": "personal care",
        "coffee": "beverage",
        "vitamin": "supplement",
        "charger": "electronics",
        "cable": "electronics",
    }
    for token, category in mapping.items():
        if token in lowered:
            return category
    product_hint = product_type_hint(ocr_text)
    if product_hint:
        return product_hint
    if height > width * 1.4:
        return "tall package"
    if width > height * 1.4:
        return "wide package"
    return "product package"


def _visual_caption(*, brand_guess: str | None, colors: list[str], category_hint: str | None) -> str | None:
    parts: list[str] = []
    if brand_guess:
        parts.append(brand_guess)
    if colors:
        parts.extend(colors[:2])
    if category_hint:
        parts.append(category_hint)
    return " ".join(parts) if parts else None
