from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
from time import perf_counter
from typing import Any

from dotenv import load_dotenv

from amazon_provider import AmazonProvider
from marketplace_cache import load_cache, store_cache
from marketplace_providers import MarketplaceProvider, ProviderError, clean_text
from marketplace_types import NormalizedProduct
from walmart_provider import WalmartProvider

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

logger = logging.getLogger(__name__)
DEFAULT_PROVIDER_ORDER = ("amazon", "walmart")
MARKETPLACE_MIN_OCR_CONFIDENCE = 0.3
MARKETPLACE_MIN_VISUAL_CONFIDENCE = 0.55
MARKETPLACE_MIN_CANDIDATE_CONFIDENCE = 0.5


async def enrich_retailer_matches(
    identifiers: dict[str, object],
    *,
    crop_index: int,
    crop_count: int,
    best_candidate: dict[str, object] | None = None,
    visual_lookup_result: dict[str, object] | None = None,
) -> dict[str, object]:
    query_plan = build_query_plan(
        identifiers,
        crop_index=crop_index,
        crop_count=crop_count,
        best_candidate=best_candidate,
        visual_lookup_result=visual_lookup_result,
    )
    query = query_plan[0] if query_plan else None
    result = _base_result(query=query)
    providers_checked: list[str] = []
    raw_provider_summaries: list[dict[str, object]] = []
    if not _should_run_enrichment(
        identifiers,
        best_candidate=best_candidate,
        visual_lookup_result=visual_lookup_result,
    ):
        reason = "below_threshold"
        for provider_name in _provider_order():
            raw_provider_summaries.append(
                {
                    "provider": provider_name,
                    "status": "skipped",
                    "cache": "none",
                    "query": query,
                    "queries_tried": query_plan,
                    "latency_ms": 0.0,
                    "reason": reason,
                }
            )
        result["raw_provider_summaries"] = raw_provider_summaries
        result["skipped_reason"] = reason
        return result

    result["attempted"] = True
    all_products: list[NormalizedProduct] = []
    for provider_name in _provider_order():
        provider = _build_provider(provider_name)
        if provider is None:
            continue
        providers_checked.append(provider_name)
        summary, products = _run_provider_lookup(
                provider,
                provider_name=provider_name,
                query_plan=query_plan,
                identifiers=identifiers,
            )
        raw_provider_summaries.append(summary)
        all_products.extend(products)

    deduped_products = _dedupe_products(all_products)
    sorted_products = sorted(deduped_products, key=lambda item: item.confidence, reverse=True)
    top_match = sorted_products[0].as_dict() if sorted_products else None
    alternative_matches = [item.as_dict() for item in sorted_products[1:4]]
    lookup_path = [summary["provider"] for summary in raw_provider_summaries if summary["status"] in {"cache", "live"}]
    result["top_match"] = top_match
    result["alternative_matches"] = alternative_matches
    result["providers_checked"] = providers_checked
    result["cache_hit"] = any(summary["status"] == "cache" for summary in raw_provider_summaries)
    result["lookup_path"] = lookup_path
    result["raw_provider_summaries"] = raw_provider_summaries
    result["price_results"] = [item.to_price_result(query=query) for item in sorted_products]
    result["skipped_reason"] = None if lookup_path or providers_checked else "no_supported_provider"
    return result


def build_query_plan(
    identifiers: dict[str, object],
    *,
    crop_index: int,
    crop_count: int,
    best_candidate: dict[str, object] | None = None,
    visual_lookup_result: dict[str, object] | None = None,
) -> list[str]:
    upc = clean_text(identifiers.get("upc"))
    brand = clean_text(identifiers.get("brand"))
    model = clean_text(identifiers.get("model"))
    ocr_text = clean_text(identifiers.get("ocr_text"))
    identifier_phrase = clean_text(identifiers.get("identifier_phrase"))
    best_name = clean_text(best_candidate.get("product_name")) if best_candidate else None
    visual_title = clean_text(visual_lookup_result.get("top_match")) if visual_lookup_result else None

    plan: list[str] = []
    seen: set[str] = set()

    def add_query(*parts: str | None) -> None:
        query = _merge_query_parts(parts)
        query = clean_text(query)
        if not query:
            return
        if len(query) > 180:
            query = query[:180].rstrip()
        normalized = query.lower()
        if normalized in seen:
            return
        seen.add(normalized)
        plan.append(query)

    if upc:
        add_query(upc)
    if brand and model:
        add_query(brand, model)
    if model:
        add_query(model)
    if brand and best_name:
        add_query(brand, best_name)
    if identifier_phrase:
        add_query(identifier_phrase)
    if brand and ocr_text:
        add_query(brand, _compact_ocr_phrase(ocr_text))
    if best_name:
        add_query(best_name)
    if visual_title:
        add_query(visual_title)
    if ocr_text:
        add_query(_compact_ocr_phrase(ocr_text))

    if crop_count > 1 and not upc and plan:
        plan = [query if query.endswith(f"item {crop_index + 1}") else f"{query} item {crop_index + 1}" for query in plan]
    return plan


def _run_provider_lookup(
    provider: MarketplaceProvider,
    *,
    provider_name: str,
    query_plan: list[str],
    identifiers: dict[str, object],
) -> tuple[dict[str, object], list[NormalizedProduct]]:
    query = query_plan[0] if query_plan else None
    if not provider.is_configured():
        summary = _summary(
            provider=provider_name,
            status="skipped",
            cache="none",
            query=query,
            queries_tried=query_plan,
            latency_ms=0.0,
            reason="missing_credentials",
        )
        logger.info("marketplace provider skipped provider=%s reason=%s", provider_name, "missing_credentials")
        return summary, []

    if not query:
        summary = _summary(
            provider=provider_name,
            status="skipped",
            cache="none",
            query=query,
            queries_tried=query_plan,
            latency_ms=0.0,
            reason="empty_query",
        )
        logger.info("marketplace provider skipped provider=%s reason=%s", provider_name, "empty_query")
        return summary, []

    upc = clean_text(identifiers.get("upc"))
    model = clean_text(identifiers.get("model"))
    brand = clean_text(identifiers.get("brand"))
    tried_queries: list[str] = []
    last_reason = "no_results"
    total_latency_ms = 0.0

    for planned_query in query_plan:
        tried_queries.append(planned_query)
        cached = load_cache(provider_name, "search_product", upc=upc, query=planned_query, model=model)
        if cached:
            results = [_product_from_dict(item) for item in cached.get("results", []) if isinstance(item, dict)]
            if results:
                summary = _summary(
                    provider=provider_name,
                    status="cache",
                    cache="hit",
                    query=planned_query,
                    queries_tried=tried_queries,
                    latency_ms=total_latency_ms,
                    reason="cache_hit",
                    result_count=len(results),
                )
                logger.info("marketplace provider cache provider=%s query=%s", provider_name, planned_query)
                return summary, results
            last_reason = "cache_empty"
            continue

        started = perf_counter()
        try:
            results = provider.search_product(
                planned_query,
                brand=brand,
                upc=upc,
                model=model,
            )
            latency_ms = round((perf_counter() - started) * 1000.0, 3)
            total_latency_ms = round(total_latency_ms + latency_ms, 3)
            store_cache(
                provider_name,
                "search_product",
                upc=upc,
                query=planned_query,
                model=model,
                payload={"results": [item.as_dict() for item in results]},
            )
            if results:
                summary = _summary(
                    provider=provider_name,
                    status="live",
                    cache="miss",
                    query=planned_query,
                    queries_tried=tried_queries,
                    latency_ms=total_latency_ms,
                    reason="ok",
                    result_count=len(results),
                )
                logger.info("marketplace provider live provider=%s query=%s latency_ms=%s", provider_name, planned_query, total_latency_ms)
                return summary, results
            last_reason = "no_results"
        except ProviderError as exc:
            latency_ms = round((perf_counter() - started) * 1000.0, 3)
            total_latency_ms = round(total_latency_ms + latency_ms, 3)
            summary = _summary(
                provider=provider_name,
                status="skipped",
                cache="miss",
                query=planned_query,
                queries_tried=tried_queries,
                latency_ms=total_latency_ms,
                reason=str(exc),
            )
            logger.warning("marketplace provider failed provider=%s reason=%s", provider_name, exc)
            return summary, []
        except Exception as exc:
            latency_ms = round((perf_counter() - started) * 1000.0, 3)
            total_latency_ms = round(total_latency_ms + latency_ms, 3)
            summary = _summary(
                provider=provider_name,
                status="skipped",
                cache="miss",
                query=planned_query,
                queries_tried=tried_queries,
                latency_ms=total_latency_ms,
                reason=f"unexpected:{type(exc).__name__}",
            )
            logger.warning("marketplace provider failed provider=%s reason=%s", provider_name, type(exc).__name__)
            return summary, []

    summary = _summary(
        provider=provider_name,
        status="skipped",
        cache="miss",
        query=query,
        queries_tried=tried_queries,
        latency_ms=total_latency_ms,
        reason=last_reason,
    )
    return summary, []


def _should_run_enrichment(
    identifiers: dict[str, object],
    *,
    best_candidate: dict[str, object] | None,
    visual_lookup_result: dict[str, object] | None,
) -> bool:
    ocr_confidence = _to_float(identifiers.get("ocr_confidence"))
    if ocr_confidence >= MARKETPLACE_MIN_OCR_CONFIDENCE:
        return True
    visual_confidence = _to_float((visual_lookup_result or {}).get("confidence"))
    if visual_confidence >= MARKETPLACE_MIN_VISUAL_CONFIDENCE:
        return True
    if clean_text(identifiers.get("upc")) or clean_text(identifiers.get("model")):
        return True
    if clean_text(identifiers.get("brand")) and clean_text(identifiers.get("ocr_text")):
        return True
    if best_candidate and _to_float(best_candidate.get("confidence")) >= MARKETPLACE_MIN_CANDIDATE_CONFIDENCE:
        return True
    return False


def _provider_order() -> tuple[str, ...]:
    raw = os.getenv("MARKETPLACE_PROVIDER_ORDER", ",".join(DEFAULT_PROVIDER_ORDER))
    parsed = [item.strip().lower() for item in raw.split(",") if item.strip()]
    return tuple(parsed or DEFAULT_PROVIDER_ORDER)


def _build_provider(provider_name: str) -> MarketplaceProvider | None:
    if provider_name == "amazon":
        return AmazonProvider()
    if provider_name == "walmart":
        return WalmartProvider()
    return None


def _dedupe_products(products: list[NormalizedProduct]) -> list[NormalizedProduct]:
    deduped: list[NormalizedProduct] = []
    seen: set[tuple[str, str]] = set()
    for product in products:
        key = (
            product.provider,
            product.provider_product_id or (product.product_url or product.title),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(product)
    return deduped


def _product_from_dict(payload: dict[str, object]) -> NormalizedProduct:
    return NormalizedProduct(
        provider=str(payload.get("provider") or ""),
        provider_product_id=str(payload.get("provider_product_id") or ""),
        title=str(payload.get("title") or ""),
        brand=clean_text(payload.get("brand")),
        price=_to_float(payload.get("price")),
        currency=clean_text(payload.get("currency")),
        image_url=clean_text(payload.get("image_url")),
        product_url=clean_text(payload.get("product_url")),
        rating=_to_float(payload.get("rating")),
        review_count=_to_int(payload.get("review_count")),
        availability=clean_text(payload.get("availability")),
        upc=clean_text(payload.get("upc")),
        model=clean_text(payload.get("model")),
        confidence=_to_float(payload.get("confidence")),
        raw_response=payload.get("raw_response") if isinstance(payload.get("raw_response"), (dict, list)) else None,
    )


def _summary(
    *,
    provider: str,
    status: str,
    cache: str,
    query: str | None,
    queries_tried: list[str],
    latency_ms: float,
    reason: str,
    result_count: int = 0,
) -> dict[str, object]:
    return {
        "provider": provider,
        "status": status,
        "cache": cache,
        "query": query,
        "queries_tried": queries_tried,
        "latency_ms": latency_ms,
        "reason": reason,
        "result_count": result_count,
    }


def _base_result(*, query: str | None) -> dict[str, object]:
    return {
        "top_match": None,
        "alternative_matches": [],
        "providers_checked": [],
        "cache_hit": False,
        "lookup_path": [],
        "raw_provider_summaries": [],
        "price_results": [],
        "attempted": False,
        "query": query,
        "skipped_reason": None,
    }


def _to_float(value: object) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _to_int(value: object) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _compact_ocr_phrase(text: str, *, max_tokens: int = 6) -> str:
    tokens = [token for token in text.split() if token]
    return " ".join(tokens[:max_tokens])


def _merge_query_parts(parts: tuple[str | None, ...]) -> str:
    merged: list[str] = []
    seen_phrases: set[str] = set()
    for raw_part in parts:
        part = clean_text(raw_part)
        if not part:
            continue
        lowered = part.lower()
        if lowered in seen_phrases:
            continue
        if merged:
            existing = " ".join(merged).lower()
            if lowered in existing:
                continue
            if existing.endswith(lowered):
                continue
            merged_tokens = existing.split()
            part_tokens = lowered.split()
            if merged_tokens and part_tokens and merged_tokens[-1] == part_tokens[0]:
                part = " ".join(part.split()[1:])
                lowered = part.lower()
                if not part:
                    continue
        seen_phrases.add(lowered)
        merged.append(part)
    return " ".join(merged)
