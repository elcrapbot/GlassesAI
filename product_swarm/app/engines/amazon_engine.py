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
    is_product_like_url,
    normalize_candidate,
    normalize_result_url,
)
from app.engines.selectors import selectors_for
from app.models import Candidate, CropEvidence, CropRecord, SearchQuery
from app.persistence import Persistence


class AmazonEngine(BaseEngine):
    name = "amazon_engine"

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
        logger = None
        try:
            page = await context.new_page()
            page.set_default_timeout(settings.search_timeout_ms)
            for query in queries:
                url = f"https://www.amazon.{settings.amazon_region}/s?k={quote_plus(query.query)}"
                loaded = await goto_with_retries(
                    page=page,
                    url=url,
                    timeout_ms=settings.search_timeout_ms,
                    retries=settings.retry_count,
                    logger=_engine_logger(persistence),
                    crop_id=crop.crop_id,
                    engine=self.name,
                    query=query.query,
                    phase="search",
                )
                if not loaded:
                    await capture_failure_artifacts(
                        page=page,
                        persistence=persistence,
                        settings=settings,
                        crop_id=crop.crop_id,
                        engine=self.name,
                        failure_key=f"search-{query.priority:03d}",
                        payload={"url": url, "query": query.query, "error": "search_navigation_failed", "phase": "search"},
                    )
                    continue
                urls = await _collect_urls(page)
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
                for visit_index, result_url in enumerate(selected_urls):
                    detail_page = await context.new_page()
                    detail_page.set_default_timeout(settings.nav_timeout_ms)
                    candidate = await _visit_product_page(
                        page=detail_page,
                        crop_id=crop.crop_id,
                        query=query.query,
                        url=result_url,
                        persistence=persistence,
                        settings=settings,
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


async def _collect_urls(page: Any) -> list[str]:
    urls: list[str] = []
    for selector in selectors_for("amazon", "result_links"):
        locator = page.locator(selector)
        count = await locator.count()
        if not count:
            continue
        for index in range(min(count, 8)):
            href = normalize_result_url(await locator.nth(index).get_attribute("href"), base_url=page.url)
            if is_product_like_url(href):
                urls.append(href)
        if urls:
            break
    if not urls:
        locator = page.locator("a[href]")
        count = await locator.count()
        for index in range(min(count, 24)):
            href = normalize_result_url(await locator.nth(index).get_attribute("href"), base_url=page.url)
            if is_product_like_url(href):
                urls.append(href)
    return list(dict.fromkeys(urls))


async def _visit_product_page(
    *,
    page: Any,
    crop_id: str,
    query: str,
    url: str,
    persistence: Persistence,
    settings: Settings,
    attempt: int,
) -> Candidate | None:
    try:
        assessment = await goto_with_gatekeeper(
            page=page,
            url=url,
            crop_id=crop_id,
            engine="amazon_engine",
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
                engine="amazon_engine",
                query=query,
                url=url,
                outcome="failure",
                reason="gatekeeper_not_ready" if assessment is None else assessment.reason,
            )
            return None
        title = await first_text(page, selectors_for("amazon", "title"))
        price = await first_text(page, selectors_for("amazon", "price"))
        image_url = await first_attr(page, selectors_for("amazon", "image"), "src")
        brand = await first_text(page, selectors_for("amazon", "brand"))
        if not _has_parseable_product(title=title, url=page.url):
            log_parser_outcome(
                logger=_engine_logger(persistence),
                crop_id=crop_id,
                engine="amazon_engine",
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
                engine="amazon_engine",
                failure_key=f"parser-{attempt:03d}",
                payload={"url": page.url, "query": query, "phase": "parser", "reason": "missing_title_or_url"},
            )
            return None
        log_parser_outcome(
            logger=_engine_logger(persistence),
            crop_id=crop_id,
            engine="amazon_engine",
            query=query,
            url=page.url,
            outcome="success",
            reason="parsed_product_page",
            raw_confidence=0.45,
        )
        return normalize_candidate(
            engine="amazon_engine",
            source="amazon",
            crop_id=crop_id,
            query=query,
            title=title,
            url=page.url,
            image_url=image_url,
            price=price,
            brand=brand,
            model=None,
            raw_confidence=0.45,
            raw={"resolved_url": page.url, "gatekeeper_reason": assessment.reason},
        )
    except Exception as exc:
        await capture_failure_artifacts(
            page=page,
            persistence=persistence,
            settings=settings,
            crop_id=crop_id,
            engine="amazon_engine",
            failure_key=f"detail-{attempt:03d}",
            payload={"url": url, "query": query, "error": type(exc).__name__, "phase": "detail"},
        )
        return None
    finally:
        await close_page_quietly(page)


def _has_parseable_product(*, title: str | None, url: str | None) -> bool:
    if not url or not title:
        return False
    lowered_title = title.strip().lower()
    return bool(lowered_title) and lowered_title not in {"amazon.com", "search results"}


def _engine_logger(persistence: Persistence):
    from app.logging_utils import JsonLogger

    return JsonLogger(persistence.job_dir / "logs" / "job.jsonl")
