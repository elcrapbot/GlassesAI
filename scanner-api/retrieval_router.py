from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Mapping

from lookup_engine import PriceResult, build_price_result, parallel_lookup
from marketplace_query_plan import build_query_variants
from marketplace_runtime import provider_order
from ocr_extractor import extract_brand_model
from provider_capabilities import PROVIDER_CAPABILITY_MATRIX
from retailer_search import enrich_retailer_matches
from scan_support import (
    dedupe_price_results,
    empty_retailer_lookup,
    extract_retailer_price_results,
    merge_retailer_lookup,
    promote_external_visual_candidate,
    to_float,
)
from visual_lookup import run_visual_lookup
from visual_retrieval import retrieve_visual_candidates

DEFAULT_EXTERNAL_VISUAL_PROVIDER = "serpapi"
DECISION_SELECT_CANDIDATE = "select_candidate"
DECISION_UNRESOLVED = "unresolved"
VALID_DECISIONS = {DECISION_SELECT_CANDIDATE, DECISION_UNRESOLVED}
VALID_CONFIDENCE_BANDS = {"high", "medium", "low", "unresolved"}
CORRECTED_FIELD_KEYS = ("brand", "model", "product_type")


def infer_retailer_source(
    crop_metadata: dict[str, object],
    ocr_result: dict[str, object] | None,
    barcode_result: dict[str, object] | None,
) -> dict[str, object]:
    del crop_metadata, barcode_result
    text_parts = [
        str((ocr_result or {}).get("ocr_text") or ""),
        str((ocr_result or {}).get("ocr_text_raw") or ""),
        str((ocr_result or {}).get("brand") or ""),
        str((ocr_result or {}).get("model") or ""),
    ]
    text = " ".join(part for part in text_parts if part).lower()
    scores = {
        "amazon_score": 0.0,
        "costco_score": 0.0,
        "walmart_marketplace_score": 0.0,
    }
    reasoning: list[str] = []

    if any(keyword in text for keyword in ("amazon", "alexa", "echo", "kindle", "fire tv")):
        scores["amazon_score"] += 0.75
        reasoning.append("amazon-branded wording detected in OCR text")
    if any(keyword in text for keyword in ("amazon basics", "amazonbasics", "renewed")):
        scores["amazon_score"] += 0.2
        reasoning.append("amazon catalog phrasing suggests Amazon-oriented inventory")

    if any(keyword in text for keyword in ("kirkland", "costco", "costco wholesale")):
        scores["costco_score"] += 0.85
        reasoning.append("Costco or Kirkland wording detected")
    if "item #" in text or "item no" in text or "item number" in text:
        scores["costco_score"] += 0.2
        reasoning.append("item-number packaging cue suggests Costco-style text retrieval")

    if "walmart" in text:
        scores["walmart_marketplace_score"] += 0.75
        reasoning.append("Walmart wording detected")
    if any(keyword in text for keyword in ("marketplace", "seller", "distributed by", "imported by")):
        scores["walmart_marketplace_score"] += 0.2
        reasoning.append("marketplace-style packaging wording detected")

    if str((ocr_result or {}).get("brand") or "").strip() and str((ocr_result or {}).get("model") or "").strip():
        scores["walmart_marketplace_score"] += 0.15
        reasoning.append("brand/model packaging can support broader marketplace retrieval")

    if max(scores.values()) < 0.25:
        scores["walmart_marketplace_score"] = max(scores["walmart_marketplace_score"], 0.35)
        reasoning.append("defaulting to broader marketplace evidence when retailer is uncertain")

    return {
        "amazon_score": round(min(scores["amazon_score"], 1.0), 3),
        "costco_score": round(min(scores["costco_score"], 1.0), 3),
        "walmart_marketplace_score": round(min(scores["walmart_marketplace_score"], 1.0), 3),
        "reasoning": reasoning,
    }


async def retrieve_candidates(
    crop_bytes: bytes,
    crop_metadata: dict[str, object],
    ocr_result: dict[str, object] | None,
    barcode_result: dict[str, object] | None,
    judge_output: dict[str, object] | None = None,
) -> dict[str, object]:
    identifiers = _build_identifiers(crop_metadata, ocr_result, barcode_result)
    retailer_inference = infer_retailer_source(crop_metadata, ocr_result, barcode_result)
    query_variants = build_query_variants(
        identifiers,
        crop_index=_to_int(crop_metadata.get("crop_index")),
        crop_count=max(_to_int(crop_metadata.get("crop_count"), default=1), 1),
    )
    strategy_order = _build_strategy_order(
        identifiers=identifiers,
        crop_metadata=crop_metadata,
        retailer_inference=retailer_inference,
    )
    evidence = [f"retrieval strategy order: {', '.join(strategy_order)}"]
    errors: list[dict[str, object]] = []
    candidates: list[dict[str, object]] = []
    price_results: list[PriceResult] = []
    retailer_lookup = empty_retailer_lookup()
    visual_lookup_result: dict[str, object] | None = None
    visual_result = _empty_visual_result(blocker=None, mode="disabled")
    visual_errors: list[dict[str, object]] = []
    query_strings_used: list[str] = []
    extracted_evidence = _extract_router_evidence(identifiers, query_variants)

    search_limit = _to_int(crop_metadata.get("search_limit") or crop_metadata.get("crop_count"))
    crop_index = _to_int(crop_metadata.get("crop_index"))
    retailer_search_allowed = (
        crop_index < max(search_limit, 0)
        and str(crop_metadata.get("crop_type") or "") != "generic_brown_box"
    )

    strong_barcode = bool(identifiers.get("upc"))
    strong_text = _has_strong_text_signal(identifiers)

    for strategy in strategy_order:
        if strategy == "barcode_lookup" and _env_flag("ENABLE_BARCODE_LOOKUP", True) and strong_barcode:
            barcode_results = await _run_barcode_lookup(identifiers)
            if barcode_results:
                evidence.append("exact barcode lookup produced structured candidates")
                price_results.extend(barcode_results)
                candidates.extend(_price_results_to_candidates(barcode_results, "barcode"))
        elif (
            strategy == "text_lookup"
            and _env_flag("ENABLE_TEXT_RETAILER_SEARCH", True)
            and strong_text
        ):
            _extend_query_strings_from_exact_variants(
                query_strings_used,
                query_variants=query_variants,
            )
            text_results = await _run_text_lookup(identifiers)
            if text_results:
                evidence.append("OCR text/catalog retrieval produced candidates")
                price_results.extend(text_results)
                candidates.extend(_price_results_to_candidates(text_results, "ocr_text"))
        elif (
            strategy == "retailer_search"
            and _env_flag("ENABLE_TEXT_RETAILER_SEARCH", True)
            and retailer_search_allowed
        ):
            retailer_lookup = merge_retailer_lookup(
                retailer_lookup,
                await enrich_retailer_matches(
                    identifiers,
                    crop_index=crop_index,
                    crop_count=max(_to_int(crop_metadata.get("crop_count"), default=1), 1),
                ),
            )
            query_strings_used.extend(_queries_from_retailer_lookup(retailer_lookup))
            retailer_results = extract_retailer_price_results(retailer_lookup)
            if retailer_results:
                evidence.append("retailer-aware search contributed candidate offers")
                price_results.extend(retailer_results)
                candidates.extend(_price_results_to_candidates(retailer_results, "retailer_search"))
            elif retailer_lookup.get("skipped_reason"):
                evidence.append(
                    f"retailer-aware search skipped: {retailer_lookup.get('skipped_reason')}"
                )
        elif strategy == "external_visual_lookup" and _env_flag(
            "ENABLE_EXTERNAL_VISUAL_LOOKUP", True
        ):
            visual_lookup_result, visual_errors = _run_external_visual_lookup(crop_bytes)
            errors.extend(visual_errors)
            visual_result = _build_external_visual_result(visual_lookup_result, visual_errors)
            _extend_query_strings_from_visual_lookup(query_strings_used, visual_lookup_result)
            visual_result = _merge_promoted_visual_result(
                visual_result,
                visual_lookup_result=visual_lookup_result,
            )
            visual_candidates = _visual_lookup_to_price_results(visual_lookup_result)
            if visual_candidates:
                evidence.append(
                    f"external visual lookup returned matches via {visual_lookup_result.get('source') or 'unknown'}"
                )
                price_results.extend(visual_candidates)
                candidates.extend(
                    _price_results_to_candidates(visual_candidates, "visual_lookup")
                )
            else:
                reason = str((visual_lookup_result or {}).get("reason") or "no_matches")
                evidence.append(f"external visual lookup returned no usable match ({reason})")
        elif (
            strategy == "local_visual_retrieval"
            and _env_flag("ENABLE_LOCAL_VISUAL_RETRIEVAL", False)
            and crop_bytes
        ):
            local_visual = retrieve_visual_candidates(
                crop_bytes,
                crop_type=str(crop_metadata.get("crop_type") or "unknown"),
                quality_score=to_float(crop_metadata.get("quality_score")),
            ).as_dict()
            visual_result = {
                "visual_candidates": local_visual.get("visual_candidates", []),
                "visual_signal_strength": local_visual.get("visual_signal_strength", 0.0),
                "best_visual_candidate": local_visual.get("best_visual_candidate"),
                "visual_blocker": local_visual.get("visual_blocker"),
                "retrieval_mode": local_visual.get("retrieval_mode", "blocked"),
            }

    grouped_candidates, dedupe_decisions = _group_candidates(candidates)
    deduped_price_results = _representative_price_results(
        dedupe_price_results(price_results),
        grouped_candidates,
    )
    router_result = _finalize_crop_decision(
        grouped_candidates=grouped_candidates,
        identifiers=identifiers,
        retailer_inference=retailer_inference,
        extracted_evidence=extracted_evidence,
        strategy_order=strategy_order,
        query_strings_used=query_strings_used,
        dedupe_decisions=dedupe_decisions,
        evidence=evidence,
        errors=errors,
        deduped_price_results=deduped_price_results,
        retailer_lookup=retailer_lookup,
        visual_lookup_result=visual_lookup_result,
        visual_result=visual_result,
        query_variants=query_variants,
    )
    return apply_judge_selection_decision(
        router_result,
        identifiers=identifiers,
        judge_output=judge_output,
    )


def apply_judge_selection_decision(
    router_result: dict[str, object],
    *,
    identifiers: dict[str, object],
    judge_output: dict[str, object] | None = None,
    judge_debug: dict[str, object] | None = None,
) -> dict[str, object]:
    merged_result = dict(router_result)
    router_selection_decision = merged_result.get("selection_decision")
    candidates = merged_result.get("candidates")
    if not isinstance(router_selection_decision, dict):
        return merged_result
    if not isinstance(candidates, list):
        candidates = []

    base_debug = _default_judge_merge_debug(judge_output=judge_output, judge_debug=judge_debug)
    merged_result, merge_debug = _apply_validated_judge_decision(
        merged_result,
        judge_output=judge_output,
    )
    _record_judge_debug_trace(
        merged_result,
        base_debug=base_debug,
        merge_debug=merge_debug,
    )
    return merged_result


def _build_identifiers(
    crop_metadata: dict[str, object],
    ocr_result: dict[str, object] | None,
    barcode_result: dict[str, object] | None,
) -> dict[str, object]:
    merged = dict(ocr_result or {})
    merged["upc"] = (barcode_result or {}).get("value")
    merged["barcode_source"] = (barcode_result or {}).get("source")
    merged["crop_type"] = crop_metadata.get("crop_type")
    merged["crop_quality_score"] = crop_metadata.get("quality_score")
    return merged


def _build_strategy_order(
    *,
    identifiers: dict[str, object],
    crop_metadata: dict[str, object],
    retailer_inference: dict[str, object],
) -> list[str]:
    route: list[str] = []
    if identifiers.get("upc"):
        route.append("barcode_lookup")

    costco_score = to_float(retailer_inference.get("costco_score"))
    amazon_score = to_float(retailer_inference.get("amazon_score"))
    walmart_score = to_float(retailer_inference.get("walmart_marketplace_score"))
    strong_text = _has_strong_text_signal(identifiers)

    if strong_text:
        route.append("text_lookup")
    if costco_score >= 0.6:
        route.extend(["retailer_search"])
    elif amazon_score >= 0.45:
        route.extend(["retailer_search", "external_visual_lookup"])
    elif walmart_score >= 0.35:
        route.extend(["retailer_search"])
        if strong_text:
            route.append("external_visual_lookup")
    else:
        if strong_text:
            route.append("retailer_search")
        route.append("external_visual_lookup")

    crop_type = str(crop_metadata.get("crop_type") or "")
    if crop_type == "generic_brown_box":
        route = [item for item in route if item != "external_visual_lookup"]

    if (
        _env_flag("ENABLE_EXTERNAL_VISUAL_LOOKUP", True)
        and "external_visual_lookup" not in route
        and to_float(crop_metadata.get("quality_score")) >= 0.35
        and amazon_score >= 0.45
    ):
        route.append("external_visual_lookup")

    if _env_flag("ENABLE_LOCAL_VISUAL_RETRIEVAL", False):
        route.append("local_visual_retrieval")
    return list(dict.fromkeys(route))


async def _run_barcode_lookup(identifiers: dict[str, object]) -> list[PriceResult]:
    results = await parallel_lookup({"upc": identifiers.get("upc")})
    return [result for result in results if result.match_type == "exact_barcode"]


async def _run_text_lookup(identifiers: dict[str, object]) -> list[PriceResult]:
    results = await parallel_lookup(identifiers)
    return [result for result in results if result.match_type != "exact_barcode"]


def _run_external_visual_lookup(crop_bytes: bytes) -> tuple[dict[str, object], list[dict[str, object]]]:
    provider = (
        os.getenv("PRIMARY_VISUAL_PROVIDER", DEFAULT_EXTERNAL_VISUAL_PROVIDER).strip()
        or DEFAULT_EXTERNAL_VISUAL_PROVIDER
    )
    try:
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as handle:
            handle.write(crop_bytes)
            temp_path = Path(handle.name)
        result = run_visual_lookup(str(temp_path))
    except Exception as exc:
        return (
            {
                "source": provider,
                "matches": [],
                "top_match": None,
                "confidence": 0.0,
                "rank_score": 0.0,
                "reason": f"request_failed:{type(exc).__name__}",
            },
            [
                {
                    "status": "error",
                    "code": "provider_unavailable",
                    "provider": provider,
                    "message": f"Visual lookup failed: {type(exc).__name__}",
                }
            ],
        )
    finally:
        if "temp_path" in locals():
            temp_path.unlink(missing_ok=True)

    return result, _normalize_visual_errors(result)


def _normalize_visual_errors(result: dict[str, object]) -> list[dict[str, object]]:
    reason = str(result.get("reason") or "")
    source = str(
        result.get("source")
        or os.getenv("PRIMARY_VISUAL_PROVIDER", DEFAULT_EXTERNAL_VISUAL_PROVIDER)
    )
    if not reason:
        return []
    if reason == "missing_serpapi_key":
        return [
            {
                "status": "error",
                "code": "provider_unavailable",
                "provider": "serpapi",
                "message": "Visual lookup provider not configured",
            }
        ]
    if reason == "missing_bing_visual_key":
        return [
            {
                "status": "error",
                "code": "provider_unavailable",
                "provider": "bing_visual",
                "message": "Visual lookup provider not configured",
            }
        ]
    if reason == "rate_limited":
        return [
            {
                "status": "error",
                "code": "provider_rate_limited",
                "provider": source,
                "message": "Visual lookup provider rate limited the request",
            }
        ]
    if reason == "timeout":
        return [
            {
                "status": "error",
                "code": "provider_timeout",
                "provider": source,
                "message": "Visual lookup provider timed out",
            }
        ]
    if reason.startswith("http_") or reason.startswith("request_failed"):
        return [
            {
                "status": "error",
                "code": "provider_unavailable",
                "provider": source,
                "message": f"Visual lookup request failed ({reason})",
            }
        ]
    return []


def _build_external_visual_result(
    visual_lookup_result: dict[str, object] | None,
    errors: list[dict[str, object]],
) -> dict[str, object]:
    if not isinstance(visual_lookup_result, dict):
        return _empty_visual_result(blocker="provider_unavailable", mode="blocked")
    matches = visual_lookup_result.get("matches")
    if isinstance(matches, list) and matches:
        return {
            "visual_candidates": [],
            "visual_signal_strength": to_float(
                visual_lookup_result.get("confidence") or visual_lookup_result.get("rank_score")
            ),
            "best_visual_candidate": None,
            "visual_blocker": None,
            "retrieval_mode": "live",
        }
    blocker = "external_visual_unresolved"
    if errors:
        blocker = str(errors[0].get("code") or blocker)
    elif visual_lookup_result.get("reason"):
        blocker = str(visual_lookup_result.get("reason"))
    return _empty_visual_result(blocker=blocker, mode="blocked")


def _empty_visual_result(*, blocker: str | None, mode: str) -> dict[str, object]:
    return {
        "visual_candidates": [],
        "visual_signal_strength": 0.0,
        "best_visual_candidate": None,
        "visual_blocker": blocker,
        "retrieval_mode": mode,
    }


def _visual_lookup_to_price_results(visual_lookup_result: dict[str, object] | None) -> list[PriceResult]:
    if not isinstance(visual_lookup_result, dict):
        return []
    matches = visual_lookup_result.get("matches")
    if not isinstance(matches, list):
        return []
    source = str(visual_lookup_result.get("source") or "external_visual")
    results: list[PriceResult] = []
    for match in matches[:3]:
        if not isinstance(match, dict):
            continue
        title = str(match.get("title") or "").strip()
        if not title:
            continue
        results.append(
            build_price_result(
                source_type="external_visual",
                source=source,
                product_name=title,
                match_type="visual_lookup",
                confidence=to_float(match.get("rank_score") or visual_lookup_result.get("rank_score")),
                page_url=str(match.get("link") or "") or None,
                image_url=str(match.get("thumbnail") or "") or None,
                query=str(visual_lookup_result.get("top_match") or "") or None,
            )
        )
    return results


def _price_results_to_candidates(
    results: list[PriceResult],
    match_type: str,
) -> list[dict[str, object]]:
    output: list[dict[str, object]] = []
    for result in results:
        brand, model = extract_brand_model(result.product_name)
        output.append(
            {
                "title": result.product_name,
                "brand": brand,
                "model": model,
                "price": result.current_price or (result.price if result.price > 0 else None),
                "currency": None,
                "source": result.source,
                "source_type": result.source_type,
                "product_url": result.page_url,
                "image_url": result.image_url,
                "match_type": match_type,
                "confidence": result.confidence,
                "query": result.query,
                "evidence": [f"{result.source} returned {result.product_name}"],
            }
        )
    return output


def _rank_candidates(
    candidates: list[dict[str, object]],
    identifiers: dict[str, object],
    retailer_inference: dict[str, object],
) -> list[dict[str, object]]:
    ranked: list[dict[str, object]] = []
    ocr_text = str(identifiers.get("ocr_text") or "").lower()
    brand = str(identifiers.get("brand") or "").lower()
    model = str(identifiers.get("model") or "").lower()
    upc = str(identifiers.get("upc") or "").strip()
    priced_candidate_exists = any(
        isinstance(candidate.get("price"), (int, float))
        and to_float(candidate.get("price")) > 0
        for candidate in candidates
    )
    for candidate in candidates:
        score = to_float(candidate.get("confidence"))
        title = str(candidate.get("title") or "").lower()
        source = str(candidate.get("source") or "")
        match_type = str(candidate.get("match_type") or "")
        candidate_brand = str(candidate.get("brand") or "").lower()
        evidence_value = candidate.get("evidence")
        evidence = [
            item
            for item in evidence_value
            if isinstance(item, str)
        ] if isinstance(evidence_value, list) else []
        score_reasons: list[str] = []
        if match_type == "barcode" and upc:
            score += 0.45
            score_reasons.append("exact barcode match")
        if model and model in title:
            score += 0.18
            score_reasons.append("model number matched title")
        if brand and brand in title:
            score += 0.14
            score_reasons.append("brand matched title")
        elif brand and candidate_brand and brand == candidate_brand:
            score += 0.12
            score_reasons.append("brand field matched OCR brand")
        if ocr_text:
            overlap = _token_overlap(ocr_text, title)
            if overlap > 0:
                score += overlap * 0.28
                score_reasons.append(f"OCR/title overlap {overlap:.2f}")
            else:
                score -= 0.12
                score_reasons.append("no meaningful OCR overlap")
        if source == "amazon":
            score += to_float(retailer_inference.get("amazon_score")) * 0.1
            if to_float(retailer_inference.get("amazon_score")) > 0.2:
                score_reasons.append("retailer inference favored amazon")
        elif source == "walmart":
            score += to_float(retailer_inference.get("walmart_marketplace_score")) * 0.08
            if to_float(retailer_inference.get("walmart_marketplace_score")) > 0.2:
                score_reasons.append("retailer inference favored walmart marketplace")
        elif source == "costco":
            score += to_float(retailer_inference.get("costco_score")) * 0.1
            if to_float(retailer_inference.get("costco_score")) > 0.2:
                score_reasons.append("retailer inference favored costco-style query")
        price = candidate.get("price")
        if isinstance(price, (int, float)) and float(price) > 0:
            score_reasons.append("priced result")
            if float(price) < 5:
                score -= 0.05
                score_reasons.append("price looked implausibly low")
            elif float(price) <= 500:
                score += 0.03
        elif priced_candidate_exists:
            score -= 0.08
            score_reasons.append("missing price while other priced results existed")
        if _looks_vague_marketplace_match(title):
            score -= 0.12
            score_reasons.append("generic marketplace title penalty")
        ranked.append(
            {
                **candidate,
                "confidence": round(max(0.0, min(score, 1.0)), 3),
                "evidence": evidence,
                "score_reasons": score_reasons,
            }
        )
    ranked.sort(key=lambda item: to_float(item.get("confidence")), reverse=True)
    return ranked


def _token_overlap(left: str, right: str) -> float:
    left_tokens = set(_tokenize(left))
    right_tokens = set(_tokenize(right))
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens.intersection(right_tokens)) / max(len(left_tokens.union(right_tokens)), 1)


def _tokenize(text: str) -> list[str]:
    return [
        "".join(ch for ch in raw.lower() if ch.isalnum())
        for raw in text.split()
        if any(ch.isalnum() for ch in raw)
    ]


def _has_strong_text_signal(identifiers: dict[str, object]) -> bool:
    if to_float(identifiers.get("ocr_confidence")) >= 0.45:
        return True
    if str(identifiers.get("brand") or "").strip() and str(identifiers.get("model") or "").strip():
        return True
    return len(str(identifiers.get("ocr_text") or "").strip()) >= 12


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _to_int(value: object, *, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _queries_from_retailer_lookup(payload: dict[str, object]) -> list[str]:
    summaries = payload.get("raw_provider_summaries")
    if not isinstance(summaries, list):
        return []
    queries: list[str] = []
    for summary in summaries:
        if not isinstance(summary, dict):
            continue
        tried = summary.get("queries_tried")
        if isinstance(tried, list):
            queries.extend(str(item) for item in tried if item)
    return list(dict.fromkeys(queries))


def _extend_query_strings_from_exact_variants(
    query_strings_used: list[str],
    *,
    query_variants: Mapping[str, object],
) -> None:
    exact_queries = query_variants.get("exact")
    if isinstance(exact_queries, list):
        query_strings_used.extend(str(item) for item in exact_queries if isinstance(item, str))


def _extend_query_strings_from_visual_lookup(
    query_strings_used: list[str],
    visual_lookup_result: dict[str, object] | None,
) -> None:
    if isinstance(visual_lookup_result, dict) and visual_lookup_result.get("top_match"):
        query_strings_used.append(str(visual_lookup_result.get("top_match")))


def _merge_promoted_visual_result(
    visual_result: dict[str, object],
    *,
    visual_lookup_result: dict[str, object] | None,
) -> dict[str, object]:
    promoted = promote_external_visual_candidate(
        _empty_visual_result(
            blocker=str(visual_result.get("visual_blocker") or "") or None,
            mode=str(visual_result.get("retrieval_mode") or "blocked"),
        ),
        visual_lookup_result,
    )
    return {
        **visual_result,
        "visual_candidates": promoted.get("visual_candidates", visual_result["visual_candidates"]),
        "visual_signal_strength": promoted.get(
            "visual_signal_strength",
            visual_result["visual_signal_strength"],
        ),
        "best_visual_candidate": promoted.get(
            "best_visual_candidate",
            visual_result["best_visual_candidate"],
        ),
    }


def _looks_vague_marketplace_match(title: str) -> bool:
    vague_terms = {"bundle", "set", "compatible", "assorted", "replacement", "accessories"}
    tokens = set(_tokenize(title))
    return bool(tokens.intersection(vague_terms)) and len(tokens) <= 6


def _extract_router_evidence(
    identifiers: dict[str, object],
    query_variants: Mapping[str, object],
) -> dict[str, object]:
    return {
        "extracted_brand": identifiers.get("extracted_brand") or query_variants.get("extracted_brand"),
        "extracted_model": identifiers.get("extracted_model") or query_variants.get("extracted_model"),
        "extracted_capacity": identifiers.get("extracted_capacity") or query_variants.get("extracted_capacity"),
        "extracted_quantity": identifiers.get("extracted_quantity") or query_variants.get("extracted_quantity"),
        "extracted_item_number": identifiers.get("extracted_item_number") or query_variants.get("extracted_item_number"),
        "extracted_keywords": identifiers.get("extracted_keywords") or query_variants.get("extracted_keywords") or [],
        "weak_tokens": identifiers.get("weak_tokens") or query_variants.get("weak_tokens") or [],
        "extracted_color_material": identifiers.get("extracted_color_material") or query_variants.get("extracted_color_material") or [],
    }


def _extract_evidence_fields(
    identifiers: dict[str, object],
    query_variants: Mapping[str, object],
) -> dict[str, object]:
    return _extract_router_evidence(identifiers, query_variants)


def _group_candidates(
    candidates: list[dict[str, object]],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    groups: list[dict[str, object]] = []
    decisions: list[dict[str, object]] = []
    for candidate in candidates:
        matched_group: dict[str, object] | None = None
        for group in groups:
            if _same_product_identity(group, candidate):
                matched_group = group
                break
        if matched_group is None:
            group = dict(candidate)
            group["_variants"] = [candidate]
            groups.append(group)
            continue
        variants = matched_group.setdefault("_variants", [])
        assert isinstance(variants, list)
        variants.append(candidate)
        matched_group["confidence"] = max(
            to_float(matched_group.get("confidence")),
            to_float(candidate.get("confidence")),
        )
        decisions.append(
            {
                "kept_title": matched_group.get("title"),
                "collapsed_title": candidate.get("title"),
                "reason": "same_product_identity",
            }
        )
    for group in groups:
        variants = group.get("_variants")
        if not isinstance(variants, list):
            continue
        price_summary = _price_summary(variants)
        group["representative_price"] = price_summary["representative_price"]
        group["price_range"] = price_summary["price_range"]
        group["pricing_evidence"] = price_summary["pricing_evidence"]
        group.pop("_variants", None)
    return groups, decisions


def _representative_price_results(
    price_results: list[PriceResult],
    grouped_candidates: list[dict[str, object]],
) -> list[PriceResult]:
    grouped_by_title = {
        str(candidate.get("title") or ""): candidate
        for candidate in grouped_candidates
        if candidate.get("title")
    }
    normalized: list[PriceResult] = []
    for result in price_results:
        grouped = grouped_by_title.get(result.product_name)
        representative_price = grouped.get("representative_price") if grouped else None
        if isinstance(representative_price, (int, float)) and representative_price > 0:
            normalized.append(
                build_price_result(
                    source_type=result.source_type,
                    source=result.source,
                    product_name=result.product_name,
                    price=representative_price,
                    current_price=representative_price,
                    page_url=result.page_url,
                    image_url=result.image_url,
                    match_type=result.match_type,
                    confidence=result.confidence,
                    query=result.query,
                )
            )
        else:
            normalized.append(result)
    return dedupe_price_results(normalized)


def _same_product_identity(left: dict[str, object], right: dict[str, object]) -> bool:
    left_title = str(left.get("title") or "")
    right_title = str(right.get("title") or "")
    if not left_title or not right_title:
        return False
    left_brand = str(left.get("brand") or "")
    right_brand = str(right.get("brand") or "")
    brand_match = not left_brand or not right_brand or left_brand.lower() == right_brand.lower()
    return brand_match and _token_overlap(left_title, right_title) >= 0.72


def _price_summary(variants: list[dict[str, object]]) -> dict[str, object]:
    prices = sorted(
        float(price)
        for price in (variant.get("price") for variant in variants)
        if isinstance(price, (int, float)) and float(price) > 0
    )
    if not prices:
        return {
            "representative_price": None,
            "price_range": None,
            "pricing_evidence": "no priced candidates available",
        }
    if len(prices) >= 2 and prices[-1] >= prices[0] * 1.8:
        return {
            "representative_price": round(prices[0], 2),
            "price_range": [round(min(prices), 2), round(max(prices), 2)],
            "pricing_evidence": "priced outlier suppressed in favor of lower plausible price",
        }
    median_price = prices[len(prices) // 2]
    plausible_prices = [price for price in prices if price <= median_price * 1.5]
    chosen = plausible_prices[len(plausible_prices) // 2] if plausible_prices else median_price
    return {
        "representative_price": round(chosen, 2),
        "price_range": [round(min(prices), 2), round(max(prices), 2)],
        "pricing_evidence": f"{len(prices)} priced candidates considered",
    }


def _detect_conflicts(
    ranked_candidates: list[dict[str, object]],
    identifiers: dict[str, object],
) -> dict[str, bool]:
    top = ranked_candidates[:3]
    brands = {str(item.get("brand") or "").lower() for item in top if item.get("brand")}
    near_tied = (
        len(top) >= 2
        and abs(to_float(top[0].get("confidence")) - to_float(top[1].get("confidence"))) <= 0.08
        and _token_overlap(str(top[0].get("title") or ""), str(top[1].get("title") or "")) < 0.55
    )
    no_price = not any(
        isinstance(item.get("representative_price"), (int, float)) for item in top
    )
    no_overlap = not any(_candidate_has_overlap_reason(item) for item in top)
    return {
        "conflicting_brands": len(brands) > 1 and bool(identifiers.get("brand")),
        "near_tied_identities": near_tied,
        "no_meaningful_ocr_overlap": no_overlap,
        "no_price_across_top_candidates": no_price,
    }


def _confidence_band_for(
    ranked_candidates: list[dict[str, object]],
    *,
    conflict_flags: dict[str, bool],
) -> tuple[str, list[str]]:
    top_confidence = to_float(ranked_candidates[0].get("confidence")) if ranked_candidates else 0.0
    evidence_strength = len(ranked_candidates)
    return _compute_confidence_band(
        router_score=top_confidence,
        judge_override=None,
        conflict_flags=conflict_flags,
        evidence_strength=evidence_strength,
        ranked_candidates=ranked_candidates,
    )


def _compute_confidence_band(
    *,
    router_score: float,
    judge_override: dict[str, object] | None,
    conflict_flags: dict[str, bool],
    evidence_strength: int,
    ranked_candidates: list[dict[str, object]],
) -> tuple[str, list[str]]:
    del judge_override
    if not ranked_candidates:
        return "unresolved", ["no ranked candidates"]
    reasoning = [name for name, flagged in conflict_flags.items() if flagged]
    penalties = len(reasoning)
    if conflict_flags.get("near_tied_identities") and router_score < 0.75:
        return "unresolved", reasoning or ["near-tied different product identities"]
    if conflict_flags.get("conflicting_brands") and conflict_flags.get("near_tied_identities"):
        return "unresolved", reasoning or ["conflicting near-tied identities"]
    if penalties >= 2 or router_score < 0.42:
        return "unresolved", reasoning or ["top confidence below threshold"]
    if penalties == 1 or router_score < 0.55:
        return "low", reasoning or ["limited corroboration"]
    if router_score < 0.78 and evidence_strength >= 1:
        return "medium", reasoning or ["moderate evidence"]
    return "high", reasoning or ["strong corroborated evidence"]


def _why_this_won(
    candidate: dict[str, object],
    *,
    retailer_inference: dict[str, object],
) -> str:
    reasons = candidate.get("score_reasons")
    compact: list[str] = []
    if isinstance(reasons, list):
        compact.extend(str(item) for item in reasons[:3])
        if any(str(item) == "priced result" for item in reasons):
            compact.append("priced result")
    if to_float(retailer_inference.get("amazon_score")) > 0.35 and str(candidate.get("source")) == "amazon":
        compact.append("amazon inference boost")
    if to_float(retailer_inference.get("costco_score")) > 0.35 and str(candidate.get("source")) == "costco":
        compact.append("costco inference boost")
    if isinstance(candidate.get("representative_price"), (int, float)):
        compact.append(f"representative price {candidate['representative_price']}")
    return "; ".join(compact[:4]) if compact else "highest ranked candidate after retailer-aware fusion"


def _candidate_has_overlap_reason(candidate: dict[str, object]) -> bool:
    reasons = candidate.get("score_reasons")
    if not isinstance(reasons, list):
        return False
    return any(isinstance(reason, str) and "OCR/title overlap" in reason for reason in reasons)


def _build_selection_decision(
    ranked_candidates: list[dict[str, object]],
    *,
    confidence_band: str,
    retailer_inference: dict[str, object],
    extracted_evidence: dict[str, object],
) -> dict[str, object]:
    if not ranked_candidates or confidence_band == "unresolved":
        return {
            "decision": DECISION_UNRESOLVED,
            "selected_candidate_index": None,
            "confidence_band": DECISION_UNRESOLVED,
            "reasoning": _selection_reasoning(
                ranked_candidates[0] if ranked_candidates else None,
                retailer_inference=retailer_inference,
            ),
            "corrected_fields": _corrected_fields(None, extracted_evidence=extracted_evidence),
        }
    return {
        "decision": DECISION_SELECT_CANDIDATE,
        "selected_candidate_index": 0,
        "confidence_band": confidence_band,
        "reasoning": _selection_reasoning(
            ranked_candidates[0],
            retailer_inference=retailer_inference,
        ),
        "corrected_fields": _corrected_fields(
            ranked_candidates[0],
            extracted_evidence=extracted_evidence,
            has_exact_barcode=_is_exact_barcode_match_type(ranked_candidates[0].get("match_type")),
            strong_ocr_model=bool(extracted_evidence.get("extracted_model")),
        ),
    }


def _selection_reasoning(
    candidate: dict[str, object] | None,
    *,
    retailer_inference: dict[str, object],
) -> list[str]:
    if candidate is None:
        return ["no candidate cleared the resolution threshold"]
    reasons = candidate.get("score_reasons")
    compact = [
        str(reason)
        for reason in reasons
        if isinstance(reason, str) and "generic marketplace title penalty" not in reason
    ] if isinstance(reasons, list) else []
    if str(candidate.get("source") or "") == "amazon" and to_float(
        retailer_inference.get("amazon_score")
    ) > 0.35:
        compact.append("retailer inference boosted amazon-aligned candidate")
    if str(candidate.get("source") or "") == "costco" and to_float(
        retailer_inference.get("costco_score")
    ) > 0.35:
        compact.append("retailer inference boosted costco-aligned candidate")
    if str(candidate.get("source") or "") == "walmart" and to_float(
        retailer_inference.get("walmart_marketplace_score")
    ) > 0.35:
        compact.append("retailer inference boosted walmart-marketplace candidate")
    return compact[:3] or ["highest-ranked candidate after retrieval fusion"]


def _corrected_fields(
    candidate: dict[str, object] | None,
    *,
    extracted_evidence: dict[str, object],
    has_exact_barcode: bool = False,
    strong_ocr_model: bool = False,
) -> dict[str, object]:
    candidate_title = str((candidate or {}).get("title") or "")
    candidate_brand = (candidate or {}).get("brand")
    candidate_model = (candidate or {}).get("model")
    inferred_brand, inferred_model = extract_brand_model(candidate_title)
    brand_value = extracted_evidence.get("extracted_brand") or candidate_brand or inferred_brand
    model_value = extracted_evidence.get("extracted_model") or candidate_model or inferred_model
    if has_exact_barcode:
        brand_value = extracted_evidence.get("extracted_brand")
        model_value = extracted_evidence.get("extracted_model")
    elif strong_ocr_model:
        model_value = extracted_evidence.get("extracted_model")
    return _normalized_corrected_fields(
        brand=brand_value,
        model=model_value,
        product_type=None,
    )


def _apply_barcode_exact_guard(
    corrected_fields: dict[str, object],
    *,
    selected_candidate: dict[str, object] | None,
    extracted_evidence: Mapping[str, object],
) -> dict[str, object]:
    if not _is_exact_barcode_resolution(selected_candidate):
        return corrected_fields
    return _normalized_corrected_fields(
        brand=extracted_evidence.get("extracted_brand") or corrected_fields.get("brand"),
        model=extracted_evidence.get("extracted_model") or corrected_fields.get("model"),
        product_type=corrected_fields.get("product_type"),
    )


def validate_selection_decision(
    payload: object,
    *,
    candidates: list[dict[str, object]] | None = None,
) -> tuple[bool, str | None]:
    if not isinstance(payload, dict):
        return False, "judge_output_not_object"
    decision = payload.get("decision")
    if decision not in VALID_DECISIONS:
        return False, "invalid_decision"
    selected_candidate_index = payload.get("selected_candidate_index")
    if decision == DECISION_SELECT_CANDIDATE:
        if not isinstance(selected_candidate_index, int):
            return False, "select_candidate_requires_int_index"
        if candidates is not None and not 0 <= selected_candidate_index < len(candidates):
            return False, "selected_candidate_index_out_of_range"
    else:
        if selected_candidate_index is not None:
            return False, "unresolved_requires_null_index"
    confidence_band = payload.get("confidence_band")
    if confidence_band not in VALID_CONFIDENCE_BANDS:
        return False, "invalid_confidence_band"
    if decision == DECISION_UNRESOLVED and confidence_band != DECISION_UNRESOLVED:
        return False, "unresolved_requires_unresolved_confidence"
    reasoning = payload.get("reasoning")
    if not isinstance(reasoning, list) or not all(isinstance(item, str) for item in reasoning):
        return False, "invalid_reasoning"
    corrected_fields = payload.get("corrected_fields")
    return _validate_corrected_fields(corrected_fields)


def _merge_judge_selection_decision(
    router_selection_decision: dict[str, object],
    *,
    judge_output: dict[str, object] | None,
    candidates: list[dict[str, object]],
    extracted_evidence: Mapping[str, object],
) -> tuple[dict[str, object], dict[str, object] | None]:
    if not isinstance(judge_output, dict):
        return router_selection_decision, None
    is_valid, error_code = validate_selection_decision(judge_output, candidates=candidates)
    if not is_valid:
        return router_selection_decision, {
            "judge_applied": False,
            "reason": "invalid_output",
            "validation_error": error_code,
        }
    merged = dict(judge_output)
    corrected_fields = judge_output.get("corrected_fields")
    selected_candidate = _selected_candidate_from_decision(merged, candidates=candidates)
    merged["corrected_fields"] = _safe_corrected_fields_merge(
        router_selection_decision.get("corrected_fields"),
        corrected_fields,
        selected_candidate=selected_candidate,
        extracted_evidence=extracted_evidence,
    )
    return merged, {
        "judge_applied": True,
        "reason": "merged",
        "validation_error": None,
        "decision": merged.get("decision"),
        "selected_candidate_index": merged.get("selected_candidate_index"),
    }


def _safe_corrected_fields_merge(
    router_corrected_fields: object,
    judge_corrected_fields: object,
    *,
    selected_candidate: dict[str, object] | None,
    extracted_evidence: Mapping[str, object],
) -> dict[str, object]:
    base = _normalized_corrected_fields_from_object(router_corrected_fields)
    if not isinstance(judge_corrected_fields, dict):
        return base
    merged = dict(base)
    strong_ocr_model = bool(extracted_evidence.get("extracted_model"))
    judge_brand = judge_corrected_fields.get("brand")
    judge_model = judge_corrected_fields.get("model")
    judge_product_type = judge_corrected_fields.get("product_type")
    if not _is_exact_barcode_resolution(selected_candidate) and judge_brand is not None:
        merged["brand"] = judge_brand
    if not _is_exact_barcode_resolution(selected_candidate) and not strong_ocr_model and judge_model is not None:
        merged["model"] = judge_model
    if judge_product_type is not None:
        merged["product_type"] = judge_product_type
    return _apply_barcode_exact_guard(
        _normalized_corrected_fields(
            brand=merged.get("brand"),
            model=merged.get("model"),
            product_type=merged.get("product_type"),
        ),
        selected_candidate=selected_candidate,
        extracted_evidence=extracted_evidence,
    )


def _apply_validated_judge_decision(
    router_result: dict[str, object],
    *,
    judge_output: dict[str, object] | None,
) -> tuple[dict[str, object], dict[str, object] | None]:
    router_selection_decision = router_result.get("selection_decision")
    candidates = router_result.get("candidates")
    if not isinstance(router_selection_decision, dict) or not isinstance(candidates, list):
        return router_result, None
    selection_decision, merge_debug = _merge_judge_selection_decision(
        router_selection_decision,
        judge_output=judge_output,
        candidates=candidates,
        extracted_evidence=_router_extracted_evidence(router_result),
    )
    merged_result = dict(router_result)
    merged_result["selection_decision"] = selection_decision
    if isinstance(merge_debug, dict) and bool(merge_debug.get("judge_applied")):
        merged_result = _apply_selection_decision_to_router_result(
            merged_result,
            selection_decision=selection_decision,
        )
    return merged_result, merge_debug


def _router_extracted_evidence(router_result: Mapping[str, object]) -> Mapping[str, object]:
    extracted_evidence = router_result.get("extracted_evidence")
    return extracted_evidence if isinstance(extracted_evidence, Mapping) else {}


def _is_exact_barcode_resolution(selected_candidate: Mapping[str, object] | None) -> bool:
    return _is_exact_barcode_match_type((selected_candidate or {}).get("match_type"))


def _record_judge_debug_trace(
    router_result: dict[str, object],
    *,
    base_debug: dict[str, object],
    merge_debug: dict[str, object] | None,
) -> None:
    debug_trace = router_result.get("debug_trace")
    if _env_flag("RETRIEVAL_ROUTER_DEBUG", False) and isinstance(debug_trace, dict):
        debug_trace["judge_merge"] = _combine_judge_merge_debug(base_debug, merge_debug)


def _record_router_debug_trace(
    *,
    extracted_evidence: dict[str, object],
    retailer_inference: dict[str, object],
    strategy_order: list[str],
    query_strings_used: list[str],
    conflict_flags: dict[str, bool],
    dedupe_decisions: list[dict[str, object]],
    confidence_band_reasoning: list[str],
    ranked_candidates: list[dict[str, object]],
) -> dict[str, object] | None:
    return _build_debug_trace(
        extracted_evidence=extracted_evidence,
        retailer_inference=retailer_inference,
        strategy_order=strategy_order,
        query_strings_used=query_strings_used,
        conflict_flags=conflict_flags,
        dedupe_decisions=dedupe_decisions,
        confidence_band_reasoning=confidence_band_reasoning,
        ranked_candidates=ranked_candidates,
    )


def _select_router_candidate(
    ranked_candidates: list[dict[str, object]],
    *,
    confidence_band: str,
    retailer_inference: dict[str, object],
    extracted_evidence: dict[str, object],
) -> tuple[dict[str, object] | None, dict[str, object]]:
    top_candidate = _annotated_top_candidate(
        ranked_candidates,
        confidence_band=confidence_band,
        retailer_inference=retailer_inference,
    )
    selection_decision = _build_selection_decision(
        ranked_candidates,
        confidence_band=confidence_band,
        retailer_inference=retailer_inference,
        extracted_evidence=extracted_evidence,
    )
    return top_candidate, selection_decision


def _score_candidates(
    grouped_candidates: list[dict[str, object]],
    *,
    identifiers: dict[str, object],
    retailer_inference: dict[str, object],
) -> list[dict[str, object]]:
    return _rank_candidates(grouped_candidates, identifiers, retailer_inference)


def _finalize_crop_decision(
    *,
    grouped_candidates: list[dict[str, object]],
    identifiers: dict[str, object],
    retailer_inference: dict[str, object],
    extracted_evidence: dict[str, object],
    strategy_order: list[str],
    query_strings_used: list[str],
    dedupe_decisions: list[dict[str, object]],
    evidence: list[str],
    errors: list[dict[str, object]],
    deduped_price_results: list[PriceResult],
    retailer_lookup: dict[str, object],
    visual_lookup_result: dict[str, object] | None,
    visual_result: dict[str, object],
    query_variants: Mapping[str, object],
) -> dict[str, object]:
    ranked_candidates = _score_candidates(
        grouped_candidates,
        identifiers=identifiers,
        retailer_inference=retailer_inference,
    )
    conflict_flags = _detect_conflicts(ranked_candidates, identifiers)
    confidence_band, confidence_band_reasoning = _compute_confidence_band(
        router_score=to_float(ranked_candidates[0].get("confidence")) if ranked_candidates else 0.0,
        judge_override=None,
        conflict_flags=conflict_flags,
        evidence_strength=len(ranked_candidates),
        ranked_candidates=ranked_candidates,
    )
    top_candidate, selection_decision = _select_router_candidate(
        ranked_candidates,
        confidence_band=confidence_band,
        retailer_inference=retailer_inference,
        extracted_evidence=extracted_evidence,
    )
    status = _result_status(
        has_candidates=bool(ranked_candidates),
        has_errors=bool(errors),
        confidence_band=confidence_band,
    )
    return {
        "status": status,
        "top_candidate": top_candidate,
        "candidates": ranked_candidates[:5],
        "selection_decision": selection_decision,
        "retailer_inference": retailer_inference,
        "strategy_order": strategy_order,
        "evidence": evidence,
        "errors": errors,
        "price_results": deduped_price_results,
        "retailer_lookup": retailer_lookup,
        "visual_lookup": visual_lookup_result,
        "visual_result": visual_result,
        "query_variants": query_variants,
        "extracted_evidence": extracted_evidence,
        "conflict_flags": conflict_flags,
        "confidence_band": confidence_band,
        "confidence_band_reasoning": confidence_band_reasoning,
        "debug_trace": _record_router_debug_trace(
            extracted_evidence=extracted_evidence,
            retailer_inference=retailer_inference,
            strategy_order=strategy_order,
            query_strings_used=query_strings_used,
            conflict_flags=conflict_flags,
            dedupe_decisions=dedupe_decisions,
            confidence_band_reasoning=confidence_band_reasoning,
            ranked_candidates=ranked_candidates,
        ),
    }


def _build_router_result(
    *,
    grouped_candidates: list[dict[str, object]],
    identifiers: dict[str, object],
    retailer_inference: dict[str, object],
    extracted_evidence: dict[str, object],
    strategy_order: list[str],
    query_strings_used: list[str],
    dedupe_decisions: list[dict[str, object]],
    evidence: list[str],
    errors: list[dict[str, object]],
    deduped_price_results: list[PriceResult],
    retailer_lookup: dict[str, object],
    visual_lookup_result: dict[str, object] | None,
    visual_result: dict[str, object],
    query_variants: Mapping[str, object],
) -> dict[str, object]:
    return _finalize_crop_decision(
        grouped_candidates=grouped_candidates,
        identifiers=identifiers,
        retailer_inference=retailer_inference,
        extracted_evidence=extracted_evidence,
        strategy_order=strategy_order,
        query_strings_used=query_strings_used,
        dedupe_decisions=dedupe_decisions,
        evidence=evidence,
        errors=errors,
        deduped_price_results=deduped_price_results,
        retailer_lookup=retailer_lookup,
        visual_lookup_result=visual_lookup_result,
        visual_result=visual_result,
        query_variants=query_variants,
    )


def _selected_candidate_from_decision(
    selection_decision: dict[str, object],
    *,
    candidates: list[dict[str, object]],
) -> dict[str, object] | None:
    if str(selection_decision.get("decision") or "") != DECISION_SELECT_CANDIDATE:
        return None
    selected_candidate_index = selection_decision.get("selected_candidate_index")
    if not isinstance(selected_candidate_index, int):
        return None
    if not 0 <= selected_candidate_index < len(candidates):
        return None
    selected_candidate = candidates[selected_candidate_index]
    return selected_candidate if isinstance(selected_candidate, dict) else None


def _apply_selection_decision_to_router_result(
    router_result: dict[str, object],
    *,
    selection_decision: dict[str, object],
) -> dict[str, object]:
    merged = dict(router_result)
    candidates = merged.get("candidates")
    candidate_list = candidates if isinstance(candidates, list) else []
    decision = str(selection_decision.get("decision") or DECISION_UNRESOLVED)
    confidence_band = str(selection_decision.get("confidence_band") or DECISION_UNRESOLVED)
    merged["selected_candidate_index"] = selection_decision.get("selected_candidate_index")
    merged["confidence_band"] = confidence_band
    if decision == DECISION_UNRESOLVED:
        merged["top_candidate"] = None
        merged["status"] = DECISION_UNRESOLVED
        return merged

    selected_candidate = _selected_candidate_from_decision(
        selection_decision,
        candidates=candidate_list,
    )
    if selected_candidate is not None:
        merged["top_candidate"] = {
            **selected_candidate,
            "confidence_band": confidence_band,
        }
    merged["status"] = _result_status(
        has_candidates=bool(candidate_list),
        has_errors=bool(merged.get("errors")),
        confidence_band=confidence_band,
    )
    return merged


def _result_status(*, has_candidates: bool, has_errors: bool, confidence_band: str) -> str:
    if has_errors and not has_candidates:
        return "error"
    if not has_candidates or confidence_band == DECISION_UNRESOLVED:
        return "unresolved"
    return "ok"


def _annotated_top_candidate(
    ranked_candidates: list[dict[str, object]],
    *,
    confidence_band: str,
    retailer_inference: dict[str, object],
) -> dict[str, object] | None:
    top_candidate = ranked_candidates[0] if ranked_candidates else None
    if top_candidate is None:
        return None
    return {
        **top_candidate,
        "why_this_won": _why_this_won(
            top_candidate,
            retailer_inference=retailer_inference,
        ),
        "confidence_band": confidence_band,
    }


def _build_debug_trace(
    *,
    extracted_evidence: dict[str, object],
    retailer_inference: dict[str, object],
    strategy_order: list[str],
    query_strings_used: list[str],
    conflict_flags: dict[str, bool],
    dedupe_decisions: list[dict[str, object]],
    confidence_band_reasoning: list[str],
    ranked_candidates: list[dict[str, object]],
) -> dict[str, object] | None:
    if not _env_flag("RETRIEVAL_ROUTER_DEBUG", False):
        return None
    return {
        "extracted_evidence": extracted_evidence,
        "retailer_inference": retailer_inference,
        "provider_order": list(provider_order()),
        "strategy_order": strategy_order,
        "query_strings_used": list(dict.fromkeys(query_strings_used)),
        "conflict_flags": conflict_flags,
        "dedupe_decisions": dedupe_decisions,
        "confidence_band_reasoning": confidence_band_reasoning,
        "candidate_scoring": [
            {
                "title": candidate.get("title"),
                "source": candidate.get("source"),
                "confidence": candidate.get("confidence"),
                "score_reasons": candidate.get("score_reasons"),
            }
            for candidate in ranked_candidates[:5]
        ],
        "provider_capabilities": PROVIDER_CAPABILITY_MATRIX,
    }


def _validate_corrected_fields(payload: object) -> tuple[bool, str | None]:
    if not isinstance(payload, dict):
        return False, "invalid_corrected_fields"
    if set(payload.keys()) != set(CORRECTED_FIELD_KEYS):
        return False, "invalid_corrected_fields_keys"
    for key in CORRECTED_FIELD_KEYS:
        value = payload.get(key)
        if value is not None and not isinstance(value, str):
            return False, "invalid_corrected_field_value"
    return True, None


def _normalized_corrected_fields_from_object(payload: object) -> dict[str, object]:
    if not isinstance(payload, dict):
        return _normalized_corrected_fields(brand=None, model=None, product_type=None)
    return _normalized_corrected_fields(
        brand=payload.get("brand"),
        model=payload.get("model"),
        product_type=payload.get("product_type"),
    )


def _normalized_corrected_fields(
    *,
    brand: object,
    model: object,
    product_type: object,
) -> dict[str, object]:
    values = {"brand": brand, "model": model, "product_type": product_type}
    return {
        key: value if isinstance(value, str) else None
        for key, value in values.items()
    }


def _default_judge_merge_debug(
    *,
    judge_output: dict[str, object] | None,
    judge_debug: dict[str, object] | None,
) -> dict[str, object]:
    if isinstance(judge_debug, dict):
        return _normalized_judge_merge_debug(judge_debug)
    if isinstance(judge_output, dict):
        return _normalized_judge_merge_debug(
            {
                "judge_considered": True,
                "judge_called": True,
                "judge_applied": False,
                "reason": "judge_output_provided",
            }
        )
    return _normalized_judge_merge_debug(
        {
            "judge_considered": False,
            "judge_called": False,
            "judge_applied": False,
            "reason": "not_considered",
        }
    )


def _combine_judge_merge_debug(
    base_debug: dict[str, object],
    merge_debug: dict[str, object] | None,
) -> dict[str, object]:
    merged = dict(base_debug)
    if not isinstance(merge_debug, dict):
        return merged
    merged["judge_considered"] = True
    if "judge_applied" in merge_debug:
        merged["judge_applied"] = bool(merge_debug["judge_applied"])
    if "reason" in merge_debug and isinstance(merge_debug["reason"], str):
        merged["reason"] = merge_debug["reason"]
    validation_error = merge_debug.get("validation_error")
    if isinstance(validation_error, str) and validation_error:
        merged["validation_error"] = validation_error
    elif "validation_error" in merged:
        merged.pop("validation_error", None)
    decision = merge_debug.get("decision")
    if isinstance(decision, str) and decision:
        merged["decision"] = decision
    selected_candidate_index = merge_debug.get("selected_candidate_index")
    if isinstance(selected_candidate_index, int):
        merged["selected_candidate_index"] = selected_candidate_index
    elif "selected_candidate_index" in merged:
        merged.pop("selected_candidate_index", None)
    return merged


def _normalized_judge_merge_debug(payload: dict[str, object]) -> dict[str, object]:
    return {
        "judge_considered": bool(payload.get("judge_considered")),
        "judge_called": bool(payload.get("judge_called")),
        "judge_applied": bool(payload.get("judge_applied")),
        "reason": str(payload.get("reason") or "unknown"),
        **(
            {"validation_error": str(payload["validation_error"])}
            if isinstance(payload.get("validation_error"), str)
            and str(payload.get("validation_error"))
            else {}
        ),
        **(
            {"decision": str(payload["decision"])}
            if isinstance(payload.get("decision"), str) and str(payload.get("decision"))
            else {}
        ),
        **(
            {"selected_candidate_index": int(payload["selected_candidate_index"])}
            if isinstance(payload.get("selected_candidate_index"), int)
            else {}
        ),
    }


def _is_exact_barcode_match_type(value: object) -> bool:
    return str(value or "").strip().lower() in {"barcode", "exact_barcode", "barcode_exact"}
