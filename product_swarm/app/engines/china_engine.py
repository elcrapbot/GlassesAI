from __future__ import annotations

from typing import Any
from urllib.parse import quote_plus

from app.config import Settings
from app.engines.base import BaseEngine
from app.engines.navigation_utils import (
    capture_failure_artifacts,
    close_page_quietly,
    goto_with_gatekeeper,
    goto_with_retries,
    log_parser_outcome,
    log_result_links,
    select_navigation_targets,
)
from app.engines.parser_utils import (
    first_attr,
    first_text,
    normalize_candidate,
    normalize_result_url,
)
from app.engines.selectors import selectors_for
from app.models import Candidate, CropEvidence, CropRecord, SearchQuery
from app.persistence import Persistence


class ChinaEngine(BaseEngine):
    name = "china_engine"

    async def search_crop(
        self,
        crop: CropRecord,
        evidence: CropEvidence,
        queries: list[SearchQuery],
        settings: Settings,
        persistence: Persistence,
        browser: Any | None,
    ) -> list[Candidate]:
        del evidence
        if browser is None:
            return []
        context = await browser.new_context()
        try:
            candidates: list[Candidate] = []
            if settings.taobao_enabled:
                candidates.extend(await _run_taobao_flow(context=context, crop=crop, queries=queries, settings=settings, persistence=persistence))
            if settings.jd_enabled:
                candidates.extend(await _run_jd_flow(context=context, crop=crop, queries=queries, settings=settings, persistence=persistence))
            return candidates[: settings.max_results_per_engine]
        finally:
            await context.close()


async def _run_taobao_flow(*, context: Any, crop: CropRecord, queries: list[SearchQuery], settings: Settings, persistence: Persistence) -> list[Candidate]:
    page = await context.new_page()
    page.set_default_timeout(settings.search_timeout_ms)
    candidates: list[Candidate] = []
    attempted_urls: set[str] = set()
    try:
        for query in queries:
            url = f"https://s.taobao.com/search?q={quote_plus(query.query)}"
            loaded = await goto_with_retries(
                page=page,
                url=url,
                timeout_ms=settings.search_timeout_ms,
                retries=settings.retry_count,
                logger=_engine_logger(persistence),
                crop_id=crop.crop_id,
                engine="china_engine",
                query=query.query,
                phase="search_taobao",
            )
            if not loaded:
                await capture_failure_artifacts(
                    page=page,
                    persistence=persistence,
                    settings=settings,
                    crop_id=crop.crop_id,
                    engine="china_engine",
                    failure_key=f"taobao-search-{query.priority:03d}",
                    payload={"url": url, "query": query.query, "site": "taobao", "error": "search_navigation_failed", "phase": "search"},
                )
                continue
            urls = await _collect_urls(page, "taobao")
            selected_urls = select_navigation_targets(query=query.query, urls=urls, settings=settings, attempted_urls=attempted_urls)
            log_result_links(
                logger=_engine_logger(persistence),
                crop_id=crop.crop_id,
                engine="china_engine",
                query=query.query,
                phase="search_taobao",
                raw_urls=urls,
                kept_urls=selected_urls,
            )
            for visit_index, result_url in enumerate(selected_urls):
                detail_page = await context.new_page()
                detail_page.set_default_timeout(settings.nav_timeout_ms)
                candidate = await _visit_market_page(page=detail_page, site="taobao", crop_id=crop.crop_id, query=query.query, url=result_url, persistence=persistence, settings=settings, attempt=visit_index)
                if candidate is not None:
                    candidates.append(candidate)
            if len(candidates) >= settings.max_results_per_engine:
                break
        return candidates
    finally:
        await close_page_quietly(page)


async def _run_jd_flow(*, context: Any, crop: CropRecord, queries: list[SearchQuery], settings: Settings, persistence: Persistence) -> list[Candidate]:
    page = await context.new_page()
    page.set_default_timeout(settings.search_timeout_ms)
    candidates: list[Candidate] = []
    attempted_urls: set[str] = set()
    try:
        for query in queries:
            url = f"https://search.jd.com/Search?keyword={quote_plus(query.query)}"
            loaded = await goto_with_retries(
                page=page,
                url=url,
                timeout_ms=settings.search_timeout_ms,
                retries=settings.retry_count,
                logger=_engine_logger(persistence),
                crop_id=crop.crop_id,
                engine="china_engine",
                query=query.query,
                phase="search_jd",
            )
            if not loaded:
                await capture_failure_artifacts(
                    page=page,
                    persistence=persistence,
                    settings=settings,
                    crop_id=crop.crop_id,
                    engine="china_engine",
                    failure_key=f"jd-search-{query.priority:03d}",
                    payload={"url": url, "query": query.query, "site": "jd", "error": "search_navigation_failed", "phase": "search"},
                )
                continue
            urls = await _collect_urls(page, "jd")
            selected_urls = select_navigation_targets(query=query.query, urls=urls, settings=settings, attempted_urls=attempted_urls)
            log_result_links(
                logger=_engine_logger(persistence),
                crop_id=crop.crop_id,
                engine="china_engine",
                query=query.query,
                phase="search_jd",
                raw_urls=urls,
                kept_urls=selected_urls,
            )
            for visit_index, result_url in enumerate(selected_urls):
                detail_page = await context.new_page()
                detail_page.set_default_timeout(settings.nav_timeout_ms)
                candidate = await _visit_market_page(page=detail_page, site="jd", crop_id=crop.crop_id, query=query.query, url=result_url, persistence=persistence, settings=settings, attempt=visit_index)
                if candidate is not None:
                    candidates.append(candidate)
            if len(candidates) >= settings.max_results_per_engine:
                break
        return candidates
    finally:
        await close_page_quietly(page)


async def _collect_urls(page: Any, site: str) -> list[str]:
    urls: list[str] = []
    for selector in selectors_for(site, "result_links"):
        locator = page.locator(selector)
        count = await locator.count()
        if not count:
            continue
        for index in range(min(count, 8)):
            href = normalize_result_url(await locator.nth(index).get_attribute("href"), base_url=page.url)
            if href and _looks_like_market_item_url(href, site):
                urls.append(href)
        if urls:
            break
    if not urls:
        locator = page.locator("a[href]")
        count = await locator.count()
        for index in range(min(count, 24)):
            href = normalize_result_url(await locator.nth(index).get_attribute("href"), base_url=page.url)
            if href and _looks_like_market_item_url(href, site):
                urls.append(href)
    return list(dict.fromkeys(urls))


async def _visit_market_page(*, page: Any, site: str, crop_id: str, query: str, url: str, persistence: Persistence, settings: Settings, attempt: int) -> Candidate | None:
    try:
        assessment = await goto_with_gatekeeper(
            page=page,
            url=url,
            crop_id=crop_id,
            engine="china_engine",
            settings=settings,
            persistence=persistence,
            logger=_engine_logger(persistence),
            query=query,
            attempt=attempt,
        )
        if assessment is None or assessment.status != "ready":
            log_parser_outcome(
                logger=_engine_logger(persistence),
                crop_id=crop_id,
                engine="china_engine",
                query=query,
                url=url,
                outcome="failure",
                reason="gatekeeper_not_ready" if assessment is None else assessment.reason,
            )
            return None
        title = await first_text(page, selectors_for(site, "title"))
        price = await first_text(page, selectors_for(site, "price"))
        image_url = await first_attr(page, selectors_for(site, "image"), "src")
        brand = await first_text(page, selectors_for(site, "brand"))
        if not _has_parseable_product(title=title, url=page.url):
            log_parser_outcome(
                logger=_engine_logger(persistence),
                crop_id=crop_id,
                engine="china_engine",
                query=query,
                url=page.url,
                outcome="failure",
                reason="missing_title_or_url",
            )
            await capture_failure_artifacts(
                page=page,
                persistence=persistence,
                settings=settings,
                crop_id=crop_id,
                engine="china_engine",
                failure_key=f"{site}-parser-{attempt:03d}",
                payload={"url": page.url, "query": query, "site": site, "phase": "parser", "reason": "missing_title_or_url"},
            )
            return None
        log_parser_outcome(
            logger=_engine_logger(persistence),
            crop_id=crop_id,
            engine="china_engine",
            query=query,
            url=page.url,
            outcome="success",
            reason=f"parsed_{site}_product_page",
            raw_confidence=0.4,
        )
        return normalize_candidate(
            engine="china_engine",
            source=site,
            crop_id=crop_id,
            query=query,
            title=title,
            url=page.url,
            image_url=image_url,
            price=price,
            brand=brand,
            model=None,
            raw_confidence=0.4,
            raw={"resolved_url": page.url, "gatekeeper_reason": assessment.reason, "todo": "selector tuning may be needed for live sites"},
        )
    except Exception as exc:
        await capture_failure_artifacts(
            page=page,
            persistence=persistence,
            settings=settings,
            crop_id=crop_id,
            engine="china_engine",
            failure_key=f"{site}-detail-{attempt:03d}",
            payload={"url": url, "query": query, "site": site, "error": type(exc).__name__, "phase": "detail"},
        )
        return None
    finally:
        await close_page_quietly(page)


def _has_parseable_product(*, title: str | None, url: str | None) -> bool:
    if not url or not title:
        return False
    return bool(title.strip())


def _looks_like_market_item_url(url: str, site: str) -> bool:
    if site == "taobao":
        return "item.taobao.com" in url or "detail.tmall.com" in url
    if site == "jd":
        return "item.jd.com" in url
    return False


def _engine_logger(persistence: Persistence):
    from app.logging_utils import JsonLogger

    return JsonLogger(persistence.job_dir / "logs" / "job.jsonl")
