from __future__ import annotations

from typing import Any

DAY_THRESHOLDS = {
    "saturday": 60,
    "sunday": 45,
    "monday": 35,
    "default": 50,
}


async def make_decision(
    candidate: dict[str, object],
    price_results: object,
    identifiers: dict[str, object],
    day: str = "default",
) -> dict[str, object]:
    threshold = DAY_THRESHOLDS.get(day.lower(), DAY_THRESHOLDS["default"])
    confidence = _to_float(candidate.get("confidence", 0))
    value = _to_float(candidate.get("estimated_value", 0))
    name = candidate.get("product_name") or "Unknown item"
    evidence = _normalize_evidence(identifiers.get("decision_evidence"))
    has_barcode = bool(identifiers.get("upc"))
    visual_signal = _to_float(identifiers.get("visual_signal_strength"))
    quality_score = _to_float(identifiers.get("crop_quality_score"))
    ocr_text = " ".join(str(identifiers.get("ocr_text") or "").split())
    visual_support_score = _to_float(identifiers.get("visual_support_score"))
    visual_status = str(identifiers.get("visual_support_status") or "")
    visual_agreement_count = int(_to_float(identifiers.get("visual_agreement_count")))
    source_type = str(candidate.get("source_type") or "")
    match_type = str(candidate.get("match_type") or "")
    blockers = identifiers.get("quality_blockers")
    has_hard_blocker = isinstance(blockers, list) and "crop_too_wide_or_ambiguous" in blockers
    advisory_candidate = source_type in {"marketplace_enrichment", "retailer_search"}
    corroborated_candidate = (
        has_barcode
        or match_type == "exact_barcode"
        or visual_agreement_count > 0
        or bool(identifiers.get("model"))
    )
    if (
        confidence >= 0.85
        and value >= threshold
        and evidence
        and (not advisory_candidate or corroborated_candidate)
    ):
        return {
            "action": "hit",
            "speech": f"Hit. {int(value)} dollars.",
            "detail": f"Top match: {name}, {int(value)} dollars, high confidence.",
            "evidence": evidence,
        }

    if (
        confidence >= 0.65
        and value >= threshold * 1.1
        and evidence
        and (not advisory_candidate or corroborated_candidate)
    ):
        return {
            "action": "possible",
            "speech": "Possible hit.",
            "detail": f"Possible match: {name}, estimated {int(value)} dollars.",
            "evidence": evidence,
        }

    if has_barcode:
        return {
            "action": "possible",
            "speech": "Possible hit.",
            "detail": f"Partial evidence recovered for {name}.",
            "evidence": evidence or ["partial evidence recovered but pricing threshold not met"],
        }

    if has_hard_blocker and not has_barcode:
        return {
            "action": "skip",
            "speech": None,
            "detail": None,
            "evidence": evidence or ["skip because crop remained too wide or ambiguous"],
        }

    if (
        visual_status == "STRONG_CANDIDATE"
        and visual_agreement_count > 0
        and ocr_text
        and visual_support_score >= 0.9
        and quality_score >= 0.55
        and not has_hard_blocker
    ):
        return {
            "action": "possible",
            "speech": "Possible hit.",
            "detail": f"Visual/OCR agreement suggests {name}.",
            "evidence": evidence or ["visual and OCR agreement recovered a strong candidate"],
        }

    if not evidence:
        evidence = ["skip because no barcode, useful OCR, or visual evidence was recovered"]
    if price_results and not has_hard_blocker:
        evidence.append("skip because candidates remained below decision threshold")
        if advisory_candidate and not corroborated_candidate:
            evidence.append("skip because marketplace-only evidence was not corroborated")
    elif visual_signal > 0 and visual_agreement_count == 0:
        evidence.append("skip because visual-only candidate evidence is non-authoritative")
    return {"action": "skip", "speech": None, "detail": None, "evidence": evidence}


def _normalize_evidence(value: object) -> list[str]:
    if isinstance(value, list):
        return [" ".join(str(item).strip().split()) for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [" ".join(value.strip().split())]
    return []


def _to_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
