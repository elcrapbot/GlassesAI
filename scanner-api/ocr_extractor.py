from __future__ import annotations

import importlib
import os
import re
from typing import Any, cast

EASY_READER: Any | bool | None = None
PADDLE_READER: Any | bool | None = None
EASYOCR_MODULE: Any | bool | None = None
PADDLEOCR_MODULE: Any | bool | None = None
CV2_MODULE: Any | bool | None = None
NOISE_WORDS = {"item", "box", "label", "unknown", "none", "null"}
GENERIC_BRAND_WORDS = {
    "new",
    "with",
    "for",
    "and",
    "the",
    "pack",
    "kit",
    "model",
    "series",
    "premium",
    "original",
}
MODEL_LABELS = {"model", "mdl", "item", "sku"}
EASYOCR_ENABLED = os.getenv("SCANNER_ENABLE_EASYOCR", "").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
OCR_PHRASE_STOPWORDS = (
    NOISE_WORDS | GENERIC_BRAND_WORDS | {"made", "from", "with", "size", "small", "large"}
)


def extract_identifiers(image: Any) -> dict[str, object]:
    image_for_ocr = _prepare_image_for_ocr(image)
    height, width = image.shape[:2]
    text = ""
    confidence = 0.0
    engine = "none"

    paddle_result = _extract_with_paddle(image_for_ocr)
    if paddle_result is not None:
        text, confidence = paddle_result
        engine = "paddleocr"
    else:
        easy_result = _extract_with_easyocr(image_for_ocr)
        if easy_result is not None:
            text, confidence = easy_result
            engine = "easyocr"

    useful = is_useful_ocr_text(text)
    brand, model = extract_brand_model(text if useful else "")
    normalized_text = normalize_ocr_text(text if useful else "")
    identifier_phrase = extract_identifier_phrase(normalized_text, brand=brand, model=model)
    return {
        "brand": brand,
        "model": model,
        "ocr_confidence": round(confidence, 3),
        "ocr_text": normalized_text,
        "ocr_text_raw": text,
        "ocr_engine": engine,
        "ocr_useful": useful,
        "ocr_blocker": None if engine != "none" else "ocr_engine_unavailable",
        "identifier_phrase": identifier_phrase,
        "ocr_keywords": extract_keywords(normalized_text),
        "image_width": int(width),
        "image_height": int(height),
    }


def is_useful_ocr_text(text: object) -> bool:
    if not isinstance(text, str):
        return False
    normalized = " ".join(text.strip().split())
    if len(normalized) < 4:
        return False
    alnum_count = sum(ch.isalnum() for ch in normalized)
    if alnum_count < 4:
        return False
    lowered = normalized.lower()
    if lowered in NOISE_WORDS:
        return False
    unique_chars = {ch for ch in lowered if ch.isalnum()}
    if len(unique_chars) <= 1:
        return False
    digits_only = "".join(ch for ch in normalized if ch.isdigit())
    if len(digits_only) >= 8:
        return True
    dominant = max((lowered.count(ch) for ch in unique_chars), default=0)
    if dominant / max(alnum_count, 1) > 0.85:
        return False
    useful_words = [word for word in lowered.split() if word not in NOISE_WORDS]
    return bool(useful_words)


def extract_brand_model(text: object) -> tuple[str | None, str | None]:
    if not isinstance(text, str):
        return None, None
    normalized = " ".join(text.strip().split())
    if not normalized:
        return None, None
    tokens = _tokenize_text(normalized)
    brand = _extract_brand(tokens)
    model = _extract_model(normalized, tokens=tokens)
    return brand, model


def normalize_ocr_text(text: object) -> str:
    if not isinstance(text, str):
        return ""
    normalized = " ".join(text.strip().split())
    if not normalized:
        return ""
    collapsed: list[str] = []
    for token in normalized.split():
        if collapsed and collapsed[-1].lower() == token.lower():
            continue
        collapsed.append(token)
    return " ".join(collapsed)


def extract_keywords(text: object, *, max_keywords: int = 6) -> list[str]:
    if not isinstance(text, str) or not text.strip():
        return []
    keywords: list[str] = []
    seen: set[str] = set()
    for token in _tokenize_text(text):
        lowered = token.lower()
        if lowered in OCR_PHRASE_STOPWORDS:
            continue
        if len(lowered) < 3:
            continue
        if lowered in seen:
            continue
        seen.add(lowered)
        keywords.append(token)
        if len(keywords) >= max_keywords:
            break
    return keywords


def extract_identifier_phrase(
    text: object,
    *,
    brand: str | None = None,
    model: str | None = None,
    max_tokens: int = 8,
) -> str | None:
    if not isinstance(text, str) or not text.strip():
        return None
    tokens: list[str] = []
    brand_lower = brand.lower() if brand else None
    model_lower = model.lower() if model else None
    for token in _tokenize_text(text):
        lowered = token.lower()
        if lowered in OCR_PHRASE_STOPWORDS:
            continue
        if brand_lower and lowered == brand_lower:
            continue
        if model_lower and lowered == model_lower:
            continue
        tokens.append(token)
        if len(tokens) >= max_tokens:
            break
    phrase_parts: list[str] = []
    if brand:
        phrase_parts.append(brand)
    if model:
        phrase_parts.append(model)
    phrase_parts.extend(tokens)
    phrase = " ".join(dict.fromkeys(phrase_parts))
    return phrase or None


def _extract_with_paddle(image: Any) -> tuple[str, float] | None:
    global PADDLE_READER, PADDLEOCR_MODULE
    if PADDLEOCR_MODULE is None:
        PADDLEOCR_MODULE = _load_optional_module("paddleocr")
    if PADDLEOCR_MODULE is False:
        return None
    if PADDLE_READER is None:
        try:
            paddle_cls = getattr(PADDLEOCR_MODULE, "PaddleOCR")
            PADDLE_READER = paddle_cls(use_angle_cls=True, lang="en", show_log=False)
        except Exception:
            PADDLE_READER = False
    if PADDLE_READER in (None, False):
        return None
    try:
        reader = cast(Any, PADDLE_READER)
        results = reader.ocr(image, cls=True)
        lines = []
        confidences = []
        for batch in results or []:
            for item in batch or []:
                if not isinstance(item, (list, tuple)) or len(item) < 2:
                    continue
                text_data = item[1]
                if isinstance(text_data, (list, tuple)) and len(text_data) >= 2:
                    lines.append(str(text_data[0]))
                    confidences.append(float(text_data[1]))
        text = " ".join(lines).strip()
        confidence = sum(confidences) / len(confidences) if confidences else 0.0
        return text, confidence
    except Exception:
        return None


def _extract_with_easyocr(image: Any) -> tuple[str, float] | None:
    global EASY_READER, EASYOCR_MODULE
    if not EASYOCR_ENABLED:
        return None
    if EASYOCR_MODULE is None:
        EASYOCR_MODULE = _load_optional_module("easyocr")
    if EASYOCR_MODULE is False:
        return None
    if EASY_READER is None:
        try:
            module = cast(Any, EASYOCR_MODULE)
            EASY_READER = module.Reader(["en"], gpu=False)
        except Exception:
            EASY_READER = False
    if EASY_READER in (None, False) or not hasattr(EASY_READER, "readtext"):
        return None
    try:
        reader = cast(Any, EASY_READER)
        results: list[Any] = reader.readtext(image)
        text = " ".join(str(item[1]) for item in results if len(item) > 1).strip()
        confidence = 0.0
        if results:
            confidence = sum(float(item[2]) for item in results if len(item) > 2) / len(results)
        return text, confidence
    except Exception:
        return None


def _prepare_image_for_ocr(image: Any, *, max_dimension: int = 960) -> Any:
    if image is None or not getattr(image, "size", 0):
        return image
    cv2_module = _load_cv2()
    if cv2_module is False:
        return image
    height, width = image.shape[:2]
    longest_side = max(height, width)
    if longest_side <= max_dimension:
        return image
    scale = max_dimension / float(longest_side)
    new_size = (max(1, int(width * scale)), max(1, int(height * scale)))
    return cv2_module.resize(image, new_size, interpolation=cv2_module.INTER_AREA)


def _load_optional_module(module_name: str) -> Any | bool:
    try:
        return importlib.import_module(module_name)
    except Exception:
        return False


def _load_cv2() -> Any | bool:
    global CV2_MODULE
    if CV2_MODULE is None:
        CV2_MODULE = _load_optional_module("cv2")
    return CV2_MODULE


def _extract_brand(tokens: list[str]) -> str | None:
    if not tokens:
        return None
    for token in tokens:
        lowered = token.lower()
        if lowered in NOISE_WORDS or lowered in GENERIC_BRAND_WORDS:
            continue
        if len(token) < 3:
            continue
        if any(ch.isdigit() for ch in token):
            continue
        if token.isupper() and len(token) <= 2:
            continue
        return token
    return None


def _extract_model(text: str, *, tokens: list[str]) -> str | None:
    labeled_match = re.search(
        r"\b(?:model|mdl|item|sku)\s*[:#-]?\s*([A-Z0-9-]{3,})\b",
        text,
        flags=re.IGNORECASE,
    )
    if labeled_match:
        candidate = _normalize_model_token(labeled_match.group(1))
        if candidate is not None:
            return candidate

    for index, token in enumerate(tokens):
        lowered = token.lower()
        if lowered in MODEL_LABELS and index + 1 < len(tokens):
            candidate = _normalize_model_token(tokens[index + 1])
            if candidate is not None:
                return candidate

    for token in tokens:
        candidate = _normalize_model_token(token)
        if candidate is not None:
            return candidate
    return None


def _normalize_model_token(token: str) -> str | None:
    cleaned = token.strip(":#-_/")
    if len(cleaned) < 3:
        return None
    if not any(ch.isdigit() for ch in cleaned):
        return None
    if not any(ch.isalpha() for ch in cleaned):
        return None
    alnum = "".join(ch for ch in cleaned if ch.isalnum() or ch == "-")
    if len(alnum) < 3:
        return None
    lowered = alnum.lower()
    if lowered in NOISE_WORDS or lowered in GENERIC_BRAND_WORDS:
        return None
    return alnum.upper()


def _tokenize_text(text: str) -> list[str]:
    return [token for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9-]*", text) if token]
