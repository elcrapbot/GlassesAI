from __future__ import annotations

import re
from collections import Counter

MODEL_RE = re.compile(r"\b[A-Z0-9-]{4,}\b")
TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'/-]*")
STOPWORDS = {
    "and",
    "for",
    "the",
    "with",
    "that",
    "this",
    "from",
    "product",
    "package",
    "site",
}
PRODUCT_HINTS = {
    "acne",
    "control",
    "wash",
    "cleanser",
    "cream",
    "lotion",
    "salicylic",
    "salicyhe",
    "body",
    "face",
    "treatment",
}


def normalize_text(text: str) -> str:
    return " ".join(text.split()).strip()


def fuzzy_shorten(text: str, max_tokens: int) -> str:
    return " ".join(normalize_text(text).split()[:max_tokens])


def extract_model_fragments(text: str) -> list[str]:
    values: list[str] = []
    for match in MODEL_RE.findall(text.upper()):
        if any(ch.isdigit() for ch in match) and match not in values:
            values.append(match)
    return values[:5]


def extract_brand_guess(text: str) -> str | None:
    for token in normalize_text(text).split():
        clean = "".join(ch for ch in token if ch.isalpha())
        if len(clean) >= 3 and (clean[0].isupper() or clean.isupper()):
            return clean.title() if clean.isupper() else clean
    return None


def overlap_score(left: str, right: str) -> float:
    left_tokens = {token for token in normalize_text(left).lower().split() if len(token) > 2}
    right_tokens = {token for token in normalize_text(right).lower().split() if len(token) > 2}
    if not left_tokens or not right_tokens:
        return 0.0
    overlap = len(left_tokens & right_tokens)
    return overlap / max(len(left_tokens), 1)


def clean_ocr_text(text: str) -> str:
    tokens = []
    for raw in TOKEN_RE.findall(text):
        token = raw.strip(" ,.:;|")
        if not token:
            continue
        if len(token) == 1 and not token.isdigit():
            continue
        if token.lower() in STOPWORDS and token.lower() not in PRODUCT_HINTS:
            continue
        if sum(ch.isalpha() for ch in token) == 0 and len(token) < 3:
            continue
        tokens.append(token)
    return normalize_text(" ".join(tokens))


def extract_keywords(text: str, *, max_terms: int = 6) -> list[str]:
    counter: Counter[str] = Counter()
    for raw in TOKEN_RE.findall(text.lower()):
        token = raw.strip(" ,.:;|")
        if len(token) < 3:
            continue
        if token in STOPWORDS:
            continue
        counter[token] += 1
    ranked = sorted(counter.items(), key=lambda item: (-_keyword_priority(item[0]), -item[1], item[0]))
    return [token for token, _count in ranked[:max_terms]]


def evidence_quality_score(*, ocr_text: str, ocr_confidence: float, brand_guess: str | None, model_fragments: list[str]) -> float:
    score = min(ocr_confidence, 1.0) * 0.5
    keywords = extract_keywords(ocr_text, max_terms=8)
    score += min(len(keywords) / 8.0, 1.0) * 0.3
    if brand_guess:
        score += 0.1
    if model_fragments:
        score += 0.1
    return round(min(score, 1.0), 3)


def product_type_hint(text: str) -> str | None:
    lowered = text.lower()
    mapping = {
        "wash": "body wash",
        "cleanser": "cleanser",
        "cream": "cream",
        "lotion": "lotion",
        "shampoo": "shampoo",
        "serum": "serum",
        "salicylic": "salicylic treatment",
        "salicyhe": "salicylic treatment",
        "acne": "acne treatment",
    }
    for token, hint in mapping.items():
        if token in lowered:
            return hint
    return None


def _keyword_priority(token: str) -> int:
    if token in PRODUCT_HINTS:
        return 3
    if any(ch.isdigit() for ch in token):
        return 2
    return 1
