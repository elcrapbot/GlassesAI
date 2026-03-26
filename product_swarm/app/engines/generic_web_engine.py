from __future__ import annotations

from typing import Any
from urllib.parse import quote_plus, urlparse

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


class GenericWebEngine(BaseEngine):
    name = "generic_web_engine"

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
        candidates: list[Candidate] = []
        attempted_urls: set[str] = set()
        try:
            page = await context.new_page()
            page.set_default_timeout(settings.search_timeout_ms)
            for query in queries:
                urls = await _search_web(page, base_url=settings.general_search_url, query=query.query, settings=settings, persistence=persistence, crop_id=crop.crop_id)
                selected_urls = select_navigation_targets(query=query.query, urls=urls, settings=settings, attempted_urls=attempted_urls)
                log_result_links(
                    logger=_engine_logger(persistence),
                    crop_id=crop.crop_id,
                    engine=self.name,
                    query=query.query,
                    phase="search",
                    raw_urls=urls,
                    kept_urls=selected_urls,
                )
                for visit_index, url in enumerate(selected_urls):
                    detail_page = await context.new_page()
                    detail_page.set_default_timeout(settings.nav_timeout_ms)
                    candidate = await _visit_candidate_page(
                        page=detail_page,
                        engine=self.name,
                        crop_id=crop.crop_id,
                        query=query.query,
                        url=url,
                        persistence=persistence,
                        settings=settings,
                        job_crop_id=crop.crop_id,
                        attempt=visit_index,
                    )
                    if candidate is not None:
                        candidates.append(candidate)
                if len(candidates) >= settings.max_results_per_engine:
                    break
            return candidates[: settings.max_results_per_engine]
        finally:
            await close_page_quietly(locals().get("page"))
            await context.close()


async def _search_web(page: Any, *, base_url: str, query: str, settings: Settings, persistence: Persistence, crop_id: str) -> list[str]:
    search_url = _search_url(base_url=base_url, query=query)
    loaded = await goto_with_retries(
        page=page,
        url=search_url,
        timeout_ms=settings.search_timeout_ms,
        retries=settings.retry_count,
        logger=_engine_logger(persistence),
        crop_id=crop_id,
        engine="generic_web_engine",
        query=query,
        phase="search",
    )
    if not loaded:
        await capture_failure_artifacts(
            page=page,
            persistence=persistence,
            settings=settings,
            crop_id=crop_id,
            engine="generic_web_engine",
            failure_key=f"search-{abs(hash(query)) % 100000:05d}",
            payload={"query": query, "url": search_url, "error": "search_navigation_failed", "phase": "search"},
        )
        return []
    urls: list[str] = []
    current_host = urlparse(page.url).netloc.lower()
    for selector in selectors_for("generic", "result_links"):
        locator = page.locator(selector)
        count = await locator.count()
        if not count:
            continue
        for index in range(min(count, 8)):
            href = normalize_result_url(await locator.nth(index).get_attribute("href"), base_url=page.url)
            if href and not _is_search_engine_url(href, current_host=current_host):
                urls.append(href)
        if urls:
            break
    if not urls:
        urls.extend(await _fallback_anchor_urls(page))
    return list(dict.fromkeys(urls))


async def _fallback_anchor_urls(page: Any) -> list[str]:
    urls: list[str] = []
    current_host = urlparse(page.url).netloc.lower()
    locator = page.locator("a[href]")
    count = await locator.count()
    for index in range(min(count, 20)):
        href = normalize_result_url(await locator.nth(index).get_attribute("href"), base_url=page.url)
        if not href:
            continue
        href_host = urlparse(href).netloc.lower()
        if href_host == current_host or "duckduckgo.com" in href_host:
            continue
        urls.append(href)
    return urls


async def _visit_candidate_page(
    *,
    page: Any,
    engine: str,
    crop_id: str,
    query: str,
    url: str,
    persistence: Persistence,
    settings: Settings,
    job_crop_id: str,
    attempt: int,
) -> Candidate | None:
    try:
        assessment = await goto_with_gatekeeper(
            page=page,
            url=url,
            crop_id=job_crop_id,
            engine=engine,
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
                engine=engine,
                query=query,
                url=url,
                outcome="failure",
                reason="gatekeeper_not_ready" if assessment is None else assessment.reason,
            )
            return None
        title = await page.title()
        image_url = await first_attr(page, selectors_for("generic", "image"), "content")
        price = await first_text(page, selectors_for("generic", "price"))
        brand = await first_text(page, selectors_for("generic", "brand"))
        if not _has_parseable_product(title=title, url=page.url):
            log_parser_outcome(
                logger=_engine_logger(persistence),
                crop_id=crop_id,
                engine=engine,
                query=query,
                url=page.url,
                outcome="failure",
                reason="missing_title_or_url",
            )
            await capture_failure_artifacts(
                page=page,
                persistence=persistence,
                settings=settings,
                crop_id=job_crop_id,
                engine=engine,
                failure_key=f"parser-{attempt:03d}",
                payload={"url": page.url, "query": query, "phase": "parser", "reason": "missing_title_or_url"},
            )
            return None
        log_parser_outcome(
            logger=_engine_logger(persistence),
            crop_id=crop_id,
            engine=engine,
            query=query,
            url=page.url,
            outcome="success",
            reason="parsed_generic_product_page",
            raw_confidence=0.35,
        )
        return normalize_candidate(
            engine=engine,
            source="web",
            crop_id=crop_id,
            query=query,
            title=title,
            url=page.url,
            image_url=image_url,
            price=price,
            brand=brand,
            model=None,
            raw_confidence=0.35,
            raw={"resolved_url": page.url, "gatekeeper_reason": assessment.reason},
        )
    except Exception as exc:
        await capture_failure_artifacts(
            page=page,
            persistence=persistence,
            settings=settings,
            crop_id=job_crop_id,
            engine=engine,
            failure_key=f"detail-{attempt:03d}",
            payload={"url": url, "query": query, "error": type(exc).__name__, "phase": "detail"},
        )
        return None
    finally:
        await close_page_quietly(page)


def _has_parseable_product(*, title: str | None, url: str | None) -> bool:
    if not url or not title:
        return False
    lowered = title.strip().lower()
    host = urlparse(url).netloc.lower()
    if not lowered or lowered in {"duckduckgo", "search results"}:
        return False
    if "duckduckgo.com" in host:
        return False
    if any(token in lowered for token in {"privacy", "search results", "compare privacy"}):
        return False
    return True


def _search_url(*, base_url: str, query: str) -> str:
    if "duckduckgo.com" in base_url:
        return f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
    return f"{base_url}?q={quote_plus(query)}"


def _is_search_engine_url(url: str, *, current_host: str) -> bool:
    host = urlparse(url).netloc.lower()
    return host in {current_host, "duckduckgo.com", "html.duckduckgo.com"} or url.rstrip("/").endswith("/html")


def _engine_logger(persistence: Persistence):
    from app.logging_utils import JsonLogger

    return JsonLogger(persistence.job_dir / "logs" / "job.jsonl")
