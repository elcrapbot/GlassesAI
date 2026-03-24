from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class EvidenceBundle:
    ocr_text: str
    ocr_confidence: float
    upc: str | None
    barcode_source: str | None
    visual_signal_strength: float
    visual_candidates: list[dict[str, object]]
    candidate_matches: list[dict[str, object]]
    decision_evidence: list[str]


def build_decision_evidence(
    identifiers: dict[str, object],
    best_candidate: dict[str, object],
    visual_result: dict[str, object],
    visual_lookup: dict[str, object] | None,
    visual_support: dict[str, object] | None,
    retrieval_failure_reason: str | None,
    quality_blockers: list[str],
) -> list[str]:
    evidence: list[str] = []
    upc = _clean_text(identifiers.get("upc"))
    if upc:
        evidence.append(f"barcode matched identifier {upc}")

    ocr_text = _clean_text(identifiers.get("ocr_text"))
    if ocr_text:
        evidence.append(f"ocr recovered text '{ocr_text[:80]}'")

    visual_candidate = visual_result.get("best_visual_candidate")
    visual_strength = _to_float(visual_result.get("visual_signal_strength"))
    if isinstance(visual_candidate, dict) and visual_candidate.get("product_name"):
        evidence.append(
            f"visual top candidate {visual_candidate['product_name']} at similarity {visual_strength:.2f}"
        )

    if isinstance(visual_lookup, dict) and visual_lookup.get("top_match"):
        evidence.append(
            f"external visual candidate {visual_lookup['top_match']} via {visual_lookup.get('source') or 'unknown'}"
        )

    if isinstance(visual_support, dict):
        agreement_tokens = visual_support.get("agreement_tokens")
        if isinstance(agreement_tokens, list) and agreement_tokens:
            evidence.append(
                f"visual and ocr agreed on tokens: {', '.join(str(token) for token in agreement_tokens)}"
            )
        visual_status = _clean_text(visual_support.get("visual_status"))
        if visual_status and visual_status != "NONE":
            evidence.append(f"visual support status {visual_status}")

    candidate_name = _clean_text(best_candidate.get("product_name"))
    confidence = _to_float(best_candidate.get("confidence"))
    if candidate_name and confidence > 0:
        evidence.append(f"candidate {candidate_name} scored confidence {confidence:.2f}")
        source_type = _clean_text(best_candidate.get("source_type"))
        if source_type:
            evidence.append(f"candidate source type {source_type}")

    if (
        _clean_text(best_candidate.get("source_type"))
        in {"marketplace_enrichment", "retailer_search"}
        and confidence < 0.65
    ):
        evidence.append("advisory marketplace candidate remained below confidence threshold")

    if quality_blockers:
        evidence.append(f"quality blockers: {', '.join(quality_blockers)}")

    if retrieval_failure_reason:
        evidence.append(f"retrieval blocker: {retrieval_failure_reason}")
    return evidence


def build_identifier_tokens(identifiers: dict[str, object]) -> set[str]:
    tokens: set[str] = set()
    for key in ("upc", "ocr_text", "brand", "model"):
        value = _clean_text(identifiers.get(key))
        if not value:
            continue
        tokens.update(_tokenize(value))
    return tokens


def _clean_text(value: object) -> str:
    return " ".join(str(value or "").strip().split())


def _tokenize(text: str) -> list[str]:
    return [
        "".join(ch for ch in raw.lower() if ch.isalnum())
        for raw in text.split()
        if any(ch.isalnum() for ch in raw)
    ]


def _to_float(value: object) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
