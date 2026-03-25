from __future__ import annotations

import os
import tempfile
from pathlib import Path

from lookup_engine import PriceResult, build_price_result, parallel_lookup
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
) -> dict[str, object]:
    identifiers = _build_identifiers(crop_metadata, ocr_result, barcode_result)
    retailer_inference = infer_retailer_source(crop_metadata, ocr_result, barcode_result)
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
            promoted = promote_external_visual_candidate(
                _empty_visual_result(
                    blocker=str(visual_result.get("visual_blocker") or "") or None,
                    mode=str(visual_result.get("retrieval_mode") or "blocked"),
                ),
                visual_lookup_result,
            )
            visual_result = {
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

    deduped_price_results = dedupe_price_results(price_results)
    ranked_candidates = _rank_candidates(candidates, identifiers, retailer_inference)
    top_candidate = ranked_candidates[0] if ranked_candidates else None

    status = "ok" if ranked_candidates else "unresolved"
    if errors and not ranked_candidates:
        status = "error"

    return {
        "status": status,
        "top_candidate": top_candidate,
        "candidates": ranked_candidates[:5],
        "retailer_inference": retailer_inference,
        "strategy_order": strategy_order,
        "evidence": evidence,
        "errors": errors,
        "price_results": deduped_price_results,
        "retailer_lookup": retailer_lookup,
        "visual_lookup": visual_lookup_result,
        "visual_result": visual_result,
    }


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
    return [
        {
            "title": result.product_name,
            "brand": None,
            "price": result.current_price or (result.price if result.price > 0 else None),
            "currency": None,
            "source": result.source,
            "product_url": result.page_url,
            "image_url": result.image_url,
            "match_type": match_type,
            "confidence": result.confidence,
            "evidence": [f"{result.source} returned {result.product_name}"],
        }
        for result in results
    ]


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
    for candidate in candidates:
        score = to_float(candidate.get("confidence"))
        title = str(candidate.get("title") or "").lower()
        source = str(candidate.get("source") or "")
        match_type = str(candidate.get("match_type") or "")
        evidence_value = candidate.get("evidence")
        evidence = [
            item
            for item in evidence_value
            if isinstance(item, str)
        ] if isinstance(evidence_value, list) else []
        if match_type == "barcode" and upc:
            score += 0.45
            evidence.append("exact barcode match boosted ranking")
        if model and model in title:
            score += 0.18
            evidence.append("model number matched candidate title")
        if brand and brand in title:
            score += 0.1
            evidence.append("brand matched candidate title")
        if ocr_text:
            overlap = _token_overlap(ocr_text, title)
            if overlap > 0:
                score += overlap * 0.2
                evidence.append(f"OCR/title overlap {overlap:.2f}")
        if source == "amazon":
            score += to_float(retailer_inference.get("amazon_score")) * 0.1
        elif source == "walmart":
            score += to_float(retailer_inference.get("walmart_marketplace_score")) * 0.08
        elif source == "costco":
            score += to_float(retailer_inference.get("costco_score")) * 0.1
        price = candidate.get("price")
        if isinstance(price, (int, float)) and float(price) > 0:
            evidence.append("price present")
            if float(price) < 5:
                score -= 0.05
            elif float(price) <= 500:
                score += 0.03
        ranked.append(
            {
                **candidate,
                "confidence": round(max(0.0, min(score, 1.0)), 3),
                "evidence": evidence,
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
