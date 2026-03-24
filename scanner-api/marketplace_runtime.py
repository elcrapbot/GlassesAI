from __future__ import annotations

import os
from typing import Any, cast

from amazon_provider import AmazonProvider
from marketplace_providers import clean_text
from marketplace_types import NormalizedProduct
from walmart_provider import WalmartProvider

DEFAULT_PROVIDER_ORDER = ("amazon", "walmart")
JsonValue = dict[str, Any] | list[Any]


def provider_order() -> tuple[str, ...]:
    raw = os.getenv("MARKETPLACE_PROVIDER_ORDER", ",".join(DEFAULT_PROVIDER_ORDER))
    parsed = [item.strip().lower() for item in raw.split(",") if item.strip()]
    return tuple(parsed or DEFAULT_PROVIDER_ORDER)


def build_provider(provider_name: str):
    if provider_name == "amazon":
        return AmazonProvider()
    if provider_name == "walmart":
        return WalmartProvider()
    return None


def dedupe_products(products: list[NormalizedProduct]) -> list[NormalizedProduct]:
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


def product_from_dict(payload: dict[str, object]) -> NormalizedProduct:
    raw_response = payload.get("raw_response")
    return NormalizedProduct(
        provider=str(payload.get("provider") or ""),
        provider_product_id=str(payload.get("provider_product_id") or ""),
        title=str(payload.get("title") or ""),
        brand=clean_text(payload.get("brand")),
        price=to_float(payload.get("price")),
        currency=clean_text(payload.get("currency")),
        image_url=clean_text(payload.get("image_url")),
        product_url=clean_text(payload.get("product_url")),
        rating=to_float(payload.get("rating")),
        review_count=to_int(payload.get("review_count")),
        availability=clean_text(payload.get("availability")),
        upc=clean_text(payload.get("upc")),
        model=clean_text(payload.get("model")),
        confidence=to_float(payload.get("confidence")),
        raw_response=cast(JsonValue, raw_response)
        if isinstance(raw_response, (dict, list))
        else None,
    )


def summary(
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


def base_result(*, query: str | None) -> dict[str, object]:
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


def to_float(value: object) -> float:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def to_int(value: object) -> int | None:
    if not isinstance(value, (str, bytes, bytearray, int, float)):
        return None
    try:
        if isinstance(value, float):
            return int(value)
        return int(value)
    except (TypeError, ValueError):
        return None
