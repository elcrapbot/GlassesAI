from __future__ import annotations

from collections import defaultdict
from copy import deepcopy

from app.models import Candidate
from app.utils.text import extract_keywords


def fuse_candidates(candidates: list[Candidate]) -> list[Candidate]:
    grouped: dict[str, list[Candidate]] = defaultdict(list)
    for candidate in candidates:
        grouped[_fusion_key(candidate)].append(candidate)

    fused: list[Candidate] = []
    for group in grouped.values():
        best = deepcopy(max(group, key=lambda item: item.normalized_score))
        support = _support_summary(group)
        cross_engine_support = min(support["engine_count"] / 4.0, 1.0)
        best.signals["cross_engine_support"] = round(cross_engine_support, 3)
        best.normalized_score = round(min(best.normalized_score + _support_bonus(support), 1.5), 3)
        best.confidence_tier = _confidence_tier(support)
        best.fusion_explanation = {
            **best.fusion_explanation,
            "fusion_key": _fusion_key(best),
            "support": support,
            "confidence_tier": best.confidence_tier,
            "support_bonus": round(_support_bonus(support), 3),
            "group_size": len(group),
            "engines_seen": sorted({candidate.engine for candidate in group}),
            "titles_seen": [candidate.title for candidate in group[:4]],
        }
        fused.append(best)
    fused.sort(key=lambda item: item.normalized_score, reverse=True)
    return fused


def build_fusion_explanation(candidates: list[Candidate]) -> dict[str, object]:
    fused = fuse_candidates(candidates)
    return {
        "top_candidates": [
            {
                "title": candidate.title,
                "engine": candidate.engine,
                "crop_id": candidate.crop_id,
                "normalized_score": candidate.normalized_score,
                "confidence_tier": candidate.confidence_tier,
                "signals": candidate.signals,
                "fusion_explanation": candidate.fusion_explanation,
                "url": candidate.url,
            }
            for candidate in fused[:20]
        ]
    }


def _fusion_key(candidate: Candidate) -> str:
    brand = (candidate.brand or "").strip().lower()
    model = (candidate.model or "").strip().lower()
    keywords = extract_keywords(candidate.title, max_terms=5)
    semantic_key = "|".join(part for part in [candidate.crop_id, brand, model, *keywords] if part)
    if semantic_key:
        return semantic_key
    if candidate.url:
        return candidate.url.strip().lower()
    return candidate.crop_id


def _support_summary(group: list[Candidate]) -> dict[str, object]:
    engine_names = {candidate.engine for candidate in group}
    browser_engines = {candidate.engine for candidate in group if candidate.engine != "ocr_engine"}
    ocr_present = "ocr_engine" in engine_names
    browser_present = bool(browser_engines)
    strong_browser_present = any(candidate.signals.get("url_quality", 0.0) >= 0.8 for candidate in group if candidate.engine != "ocr_engine")
    avg_token_support = sum(candidate.signals.get("token_support", 0.0) for candidate in group) / max(len(group), 1)
    return {
        "engine_count": len(engine_names),
        "browser_engine_count": len(browser_engines),
        "ocr_present": ocr_present,
        "browser_present": browser_present,
        "strong_browser_present": strong_browser_present,
        "avg_token_support": round(avg_token_support, 3),
    }


def _support_bonus(support: dict[str, object]) -> float:
    bonus = 0.0
    if bool(support["browser_present"]) and bool(support["ocr_present"]):
        bonus += 0.12
    if bool(support["strong_browser_present"]):
        bonus += 0.12
    if int(support["browser_engine_count"]) >= 2:
        bonus += 0.15
    if float(support["avg_token_support"]) >= 0.4:
        bonus += 0.08
    if not bool(support["browser_present"]) and bool(support["ocr_present"]):
        bonus -= 0.08
    return bonus


def _confidence_tier(support: dict[str, object]) -> str:
    if int(support["browser_engine_count"]) >= 2:
        return "multi_engine_agreement"
    if bool(support["strong_browser_present"]):
        return "browser_candidate_confirmed"
    if bool(support["browser_present"]) and bool(support["ocr_present"]):
        return "ocr_plus_weak_browser"
    if bool(support["ocr_present"]) and not bool(support["browser_present"]):
        return "ocr_only"
    return "weak_browser_only"
