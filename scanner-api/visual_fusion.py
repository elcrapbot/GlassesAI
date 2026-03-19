from __future__ import annotations

import string


def tokenize(text: object) -> list[str]:
    if not isinstance(text, str):
        return []
    translation = str.maketrans({ch: " " for ch in string.punctuation})
    normalized = text.lower().translate(translation)
    return [token for token in normalized.split() if len(token) >= 3]


def compute_visual_support(
    visual_result: dict[str, object] | None,
    ocr_tokens: list[str],
    barcode_count: int,
) -> dict[str, object]:
    matches = visual_result.get("matches") if isinstance(visual_result, dict) else []
    if not isinstance(matches, list) or not matches:
        return {
            "support_score": 0.0,
            "agreement_tokens": [],
            "visual_status": "NONE",
            "top_match": None,
            "match_count": 0,
        }

    top_match = str(visual_result.get("top_match") or "").strip() or None
    rank_score = _to_float(visual_result.get("rank_score"))
    match_tokens = set(tokenize(top_match))
    ocr_token_set = set(tokenize(" ".join(ocr_tokens)))
    agreement_tokens = sorted(match_tokens.intersection(ocr_token_set))

    support_score = rank_score
    if len(agreement_tokens) == 1:
        support_score += 0.2
    elif len(agreement_tokens) >= 2:
        support_score += 0.3

    if barcode_count > 0:
        support_score = min(support_score, 0.89)

    support_score = round(min(max(support_score, 0.0), 1.0), 3)
    if not agreement_tokens and support_score >= 0.75:
        visual_status = "CANDIDATE"
    elif not agreement_tokens:
        visual_status = "CATEGORY_ONLY"
    elif support_score >= 0.95:
        visual_status = "STRONG_CANDIDATE"
    else:
        visual_status = "CANDIDATE"

    return {
        "support_score": support_score,
        "agreement_tokens": agreement_tokens,
        "visual_status": visual_status,
        "top_match": top_match,
        "match_count": len(matches),
    }


def _to_float(value: object) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
