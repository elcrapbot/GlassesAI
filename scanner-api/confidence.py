from __future__ import annotations

from typing import Any

from lookup_engine import PriceResult


def score_candidate(
    identifiers: dict[str, object],
    candidate: PriceResult,
) -> dict[str, object]:
    score = 0.0
    upc = _clean_token(identifiers.get("upc"))
    ocr_text = _clean_token(identifiers.get("ocr_text"))
    brand = _clean_token(identifiers.get("brand"))
    model = _clean_token(identifiers.get("model"))

    score += candidate.confidence * 0.35

    if candidate.match_type == "exact_barcode" and upc:
        score += 0.45
    elif upc:
        score += 0.1

    score += _to_float(identifiers.get("ocr_confidence")) * 0.1

    candidate_name = _clean_token(candidate.product_name)
    if ocr_text and candidate_name:
        score += _token_overlap_score(ocr_text, candidate_name) * 0.25

    if brand and candidate_name and brand.lower() in candidate_name.lower():
        score += 0.08

    if model and candidate_name and model.lower() in candidate_name.lower():
        score += 0.08

    if candidate.source_type == "retailer_search":
        score -= 0.05

    final_confidence = max(0.0, min(round(score, 3), 1.0))
    return {
        "confidence": final_confidence,
        "estimated_value": candidate.price,
        "product_name": candidate.product_name,
        "best_source": candidate.source,
        "match_type": candidate.match_type,
        "source_type": candidate.source_type,
        "page_url": candidate.page_url,
        "image_url": candidate.image_url,
        "query": candidate.query,
        "candidate_confidence": candidate.confidence,
        "current_price": candidate.current_price,
        "regular_price": candidate.regular_price,
        "sale_price": candidate.sale_price,
        "price_type": candidate.price_type,
        "member_only": candidate.member_only,
        "coupon_required": candidate.coupon_required,
        "promo_active": candidate.promo_active,
    }


def choose_best_candidate(
    identifiers: dict[str, object],
    candidates: list[PriceResult],
) -> tuple[dict[str, object], list[dict[str, object]]]:
    scored_candidates = [score_candidate(identifiers, candidate) for candidate in candidates]
    if not scored_candidates:
        return (
            {
                "confidence": 0.0,
                "estimated_value": 0.0,
                "product_name": None,
                "best_source": None,
                "match_type": None,
                "source_type": None,
                "page_url": None,
                "image_url": None,
                "query": None,
                "candidate_confidence": 0.0,
                "current_price": None,
                "regular_price": None,
                "sale_price": None,
                "price_type": "unknown",
                "member_only": False,
                "coupon_required": False,
                "promo_active": None,
            },
            [],
        )

    best = max(
        scored_candidates,
        key=lambda item: (float(item["confidence"]), float(item["estimated_value"])),
    )
    return best, scored_candidates


def _token_overlap_score(left: str, right: str) -> float:
    left_tokens = set(_tokenize(left))
    right_tokens = set(_tokenize(right))
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens.intersection(right_tokens)) / len(left_tokens.union(right_tokens))


def _tokenize(text: str) -> list[str]:
    tokens = []
    for raw in text.lower().split():
        cleaned = "".join(ch for ch in raw if ch.isalnum())
        if cleaned:
            tokens.append(cleaned)
    return tokens


def _clean_token(value: object) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).strip().split())
    return text or None


def _to_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
