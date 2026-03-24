from __future__ import annotations

from logging import Logger
from time import perf_counter
from typing import Callable

from marketplace_providers import MarketplaceProvider, ProviderError, clean_text
from marketplace_types import NormalizedProduct

SummaryBuilder = Callable[..., dict[str, object]]
CacheLoader = Callable[..., dict[str, object] | None]
CacheStorer = Callable[..., None]
ProductLoader = Callable[[dict[str, object]], NormalizedProduct]


def run_provider_lookup(
    provider: MarketplaceProvider,
    *,
    provider_name: str,
    query_plan: list[str],
    identifiers: dict[str, object],
    summary_builder: SummaryBuilder,
    cache_loader: CacheLoader,
    cache_storer: CacheStorer,
    product_loader: ProductLoader,
    logger: Logger,
) -> tuple[dict[str, object], list[NormalizedProduct]]:
    query = query_plan[0] if query_plan else None
    if not provider.is_configured():
        summary = summary_builder(
            provider=provider_name,
            status="skipped",
            cache="none",
            query=query,
            queries_tried=query_plan,
            latency_ms=0.0,
            reason="missing_credentials",
        )
        logger.info(
            "marketplace provider skipped provider=%s reason=%s",
            provider_name,
            "missing_credentials",
        )
        return summary, []

    if not query:
        summary = summary_builder(
            provider=provider_name,
            status="skipped",
            cache="none",
            query=query,
            queries_tried=query_plan,
            latency_ms=0.0,
            reason="empty_query",
        )
        logger.info(
            "marketplace provider skipped provider=%s reason=%s", provider_name, "empty_query"
        )
        return summary, []

    upc = clean_text(identifiers.get("upc"))
    model = clean_text(identifiers.get("model"))
    brand = clean_text(identifiers.get("brand"))
    tried_queries: list[str] = []
    last_reason = "no_results"
    total_latency_ms = 0.0

    for planned_query in query_plan:
        tried_queries.append(planned_query)
        cached = cache_loader(
            provider_name, "search_product", upc=upc, query=planned_query, model=model
        )
        if cached:
            cached_results = cached.get("results")
            cached_items = cached_results if isinstance(cached_results, list) else []
            results = [
                product_loader(item)
                for item in cached_items
                if isinstance(item, dict)
            ]
            if results:
                summary = summary_builder(
                    provider=provider_name,
                    status="cache",
                    cache="hit",
                    query=planned_query,
                    queries_tried=tried_queries,
                    latency_ms=total_latency_ms,
                    reason="cache_hit",
                    result_count=len(results),
                )
                logger.info(
                    "marketplace provider cache provider=%s query=%s",
                    provider_name,
                    planned_query,
                )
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
            cache_storer(
                provider_name,
                "search_product",
                upc=upc,
                query=planned_query,
                model=model,
                payload={"results": [item.as_dict() for item in results]},
            )
            if results:
                summary = summary_builder(
                    provider=provider_name,
                    status="live",
                    cache="miss",
                    query=planned_query,
                    queries_tried=tried_queries,
                    latency_ms=total_latency_ms,
                    reason="ok",
                    result_count=len(results),
                )
                logger.info(
                    "marketplace provider live provider=%s query=%s latency_ms=%s",
                    provider_name,
                    planned_query,
                    total_latency_ms,
                )
                return summary, results
            last_reason = "no_results"
        except ProviderError as exc:
            latency_ms = round((perf_counter() - started) * 1000.0, 3)
            total_latency_ms = round(total_latency_ms + latency_ms, 3)
            summary = summary_builder(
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
            summary = summary_builder(
                provider=provider_name,
                status="skipped",
                cache="miss",
                query=planned_query,
                queries_tried=tried_queries,
                latency_ms=total_latency_ms,
                reason=f"unexpected:{type(exc).__name__}",
            )
            logger.warning(
                "marketplace provider failed provider=%s reason=%s",
                provider_name,
                type(exc).__name__,
            )
            return summary, []

    summary = summary_builder(
        provider=provider_name,
        status="skipped",
        cache="miss",
        query=query,
        queries_tried=tried_queries,
        latency_ms=total_latency_ms,
        reason=last_reason,
    )
    return summary, []
