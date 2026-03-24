from __future__ import annotations

import logging
from pathlib import Path

from dotenv import load_dotenv
from marketplace_cache import load_cache, store_cache
from marketplace_lookup import run_provider_lookup as _run_provider_lookup_impl
from marketplace_providers import MarketplaceProvider, clean_text
from marketplace_query_plan import (
    build_query_plan as _build_query_plan_impl,
)
from marketplace_query_plan import (
    compact_ocr_phrase as _compact_ocr_phrase_impl,
)
from marketplace_query_plan import (
    merge_query_parts as _merge_query_parts_impl,
)
from marketplace_runtime import (
    base_result as _base_result_impl,
)
from marketplace_runtime import (
    build_provider as _build_provider_impl,
)
from marketplace_runtime import (
    dedupe_products as _dedupe_products_impl,
)
from marketplace_runtime import (
    product_from_dict as _product_from_dict_impl,
)
from marketplace_runtime import (
    provider_order as _provider_order_impl,
)
from marketplace_runtime import (
    summary as _summary_impl,
)
from marketplace_runtime import (
    to_float as _to_float_impl,
)
from marketplace_runtime import (
    to_int as _to_int_impl,
)
from marketplace_types import NormalizedProduct

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

logger = logging.getLogger(__name__)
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
    lookup_path = [
        summary["provider"]
        for summary in raw_provider_summaries
        if summary["status"] in {"cache", "live"}
    ]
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
    return _build_query_plan_impl(
        identifiers,
        crop_index=crop_index,
        crop_count=crop_count,
        best_candidate=best_candidate,
        visual_lookup_result=visual_lookup_result,
    )


def _run_provider_lookup(
    provider: MarketplaceProvider,
    *,
    provider_name: str,
    query_plan: list[str],
    identifiers: dict[str, object],
) -> tuple[dict[str, object], list[NormalizedProduct]]:
    return _run_provider_lookup_impl(
        provider,
        provider_name=provider_name,
        query_plan=query_plan,
        identifiers=identifiers,
        summary_builder=_summary,
        cache_loader=load_cache,
        cache_storer=store_cache,
        product_loader=_product_from_dict,
        logger=logger,
    )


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
    if (
        best_candidate
        and _to_float(best_candidate.get("confidence")) >= MARKETPLACE_MIN_CANDIDATE_CONFIDENCE
    ):
        return True
    return False


def _provider_order() -> tuple[str, ...]:
    return _provider_order_impl()


def _build_provider(provider_name: str) -> MarketplaceProvider | None:
    return _build_provider_impl(provider_name)


def _dedupe_products(products: list[NormalizedProduct]) -> list[NormalizedProduct]:
    return _dedupe_products_impl(products)


def _product_from_dict(payload: dict[str, object]) -> NormalizedProduct:
    return _product_from_dict_impl(payload)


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
    return _summary_impl(
        provider=provider,
        status=status,
        cache=cache,
        query=query,
        queries_tried=queries_tried,
        latency_ms=latency_ms,
        reason=reason,
        result_count=result_count,
    )


def _base_result(*, query: str | None) -> dict[str, object]:
    return _base_result_impl(query=query)


def _to_float(value: object) -> float:
    return _to_float_impl(value)


def _to_int(value: object) -> int | None:
    return _to_int_impl(value)


def _compact_ocr_phrase(text: str, *, max_tokens: int = 6) -> str:
    return _compact_ocr_phrase_impl(text, max_tokens=max_tokens)


def _merge_query_parts(parts: tuple[str | None, ...]) -> str:
    return _merge_query_parts_impl(parts)
