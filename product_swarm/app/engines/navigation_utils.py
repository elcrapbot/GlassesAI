from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import Settings
from app.engines.browser_use import (
    DeadEndNavigator,
    NavigationGatekeeper,
    PageAssessment,
    SearchResultReranker,
    SelfReflectionPlanner,
    save_ui_map,
)
from app.logging_utils import JsonLogger
from app.persistence import Persistence


async def goto_with_gatekeeper(
    *,
    page: Any,
    url: str,
    crop_id: str,
    engine: str,
    settings: Settings,
    persistence: Persistence,
    logger: JsonLogger | None,
    query: str,
    attempt: int = 0,
) -> PageAssessment | None:
    resolved_logger = _resolved_logger(logger=logger, persistence=persistence)
    gatekeeper = NavigationGatekeeper(settings=settings, logger=resolved_logger)
    dead_end = DeadEndNavigator(settings=settings, persistence=persistence, logger=resolved_logger)
    reflection = SelfReflectionPlanner()
    loaded = await goto_with_retries(
        page=page,
        url=url,
        timeout_ms=settings.nav_timeout_ms,
        retries=settings.retry_count,
        logger=resolved_logger,
        crop_id=crop_id,
        engine=engine,
        query=query,
        phase="detail",
    )
    if not loaded:
        return None
    assessment = await gatekeeper.assess_page(page)
    await save_ui_map(
        page=page,
        persistence=persistence,
        crop_id=crop_id,
        engine=engine,
        name=f"page_{attempt}",
        limit=settings.interactive_elements_limit,
    )
    resolved_logger.log(
        "gatekeeper_decision",
        crop_id=crop_id,
        engine=engine,
        url=assessment.url,
        status=assessment.status,
        reason=assessment.reason,
        query=query,
        attempt=attempt,
    )
    if settings.browser_debug_mode:
        await write_navigation_trace(
            persistence=persistence,
            crop_id=crop_id,
            engine=engine,
            name=f"goto_{attempt}",
            payload={
                "url": url,
                "query": query,
                "attempt": attempt,
                "assessment": {
                    "status": assessment.status,
                    "reason": assessment.reason,
                    "title": assessment.title,
                    "url": assessment.url,
                    "interactive_count": len(assessment.interactive_elements),
                },
            },
        )
    review = reflection.reflect(query=query, page_assessment=assessment)
    resolved_logger.log("self_reflection", crop_id=crop_id, engine=engine, url=url, suggested_action=review["suggested_action"], hints=review["hints"])
    if assessment.status == "ready":
        return assessment
    if settings.backtrack_limit > 0:
        recovered = await dead_end.recover(page=page, crop_id=crop_id, engine=engine, assessment=assessment, attempt=attempt)
        resolved_logger.log(
            "dead_end_recovery_attempt",
            crop_id=crop_id,
            engine=engine,
            url=url,
            recovered=recovered,
            reason=assessment.reason,
            attempt=attempt,
        )
    return assessment


def rerank_urls(
    *,
    query: str,
    urls: list[str],
    settings: Settings,
) -> list[str]:
    reranker = SearchResultReranker()
    return reranker.rerank(
        query=query,
        urls=urls,
        site_hints=settings.generic_search_site_hints,
        limit=settings.rerank_results_limit,
    )


def select_navigation_targets(*, query: str, urls: list[str], settings: Settings, attempted_urls: set[str]) -> list[str]:
    ranked = rerank_urls(query=query, urls=urls, settings=settings)
    targets: list[str] = []
    for url in ranked:
        key = url.strip().lower()
        if not key or key in attempted_urls:
            continue
        attempted_urls.add(key)
        targets.append(url)
        if len(targets) >= settings.max_pages_per_query:
            break
    return targets


def log_result_links(
    *,
    logger: JsonLogger,
    crop_id: str,
    engine: str,
    query: str,
    phase: str,
    raw_urls: list[str],
    kept_urls: list[str],
) -> None:
    logger.log(
        "result_links_harvested",
        crop_id=crop_id,
        engine=engine,
        query=query,
        phase=phase,
        raw_result_links_found=len(raw_urls),
        links_kept_after_rerank=len(kept_urls),
        raw_result_links_preview=raw_urls[:8],
        kept_links_preview=kept_urls[:5],
    )


async def write_navigation_trace(
    *,
    persistence: Persistence,
    crop_id: str,
    engine: str,
    name: str,
    payload: dict[str, object],
) -> Path:
    trace_dir = persistence.artifacts_dir / crop_id / engine / "navigation"
    trace_dir.mkdir(parents=True, exist_ok=True)
    path = trace_dir / f"{name}.trace.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    persistence.save_artifact(
        job_id=persistence.job_dir.name,
        crop_id=crop_id,
        engine=engine,
        kind="navigation_trace",
        path=path,
        payload={"name": name},
    )
    return path


async def goto_with_retries(
    *,
    page: Any,
    url: str,
    timeout_ms: int,
    retries: int,
    logger: JsonLogger,
    crop_id: str,
    engine: str,
    query: str,
    phase: str,
) -> bool:
    last_error = ""
    for attempt in range(retries + 1):
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            logger.log(
                "page_load_outcome",
                crop_id=crop_id,
                engine=engine,
                url=url,
                query=query,
                phase=phase,
                attempt=attempt,
                outcome="loaded",
            )
            return True
        except Exception as exc:
            last_error = type(exc).__name__
            logger.log(
                "page_load_outcome",
                crop_id=crop_id,
                engine=engine,
                url=url,
                query=query,
                phase=phase,
                attempt=attempt,
                outcome="error",
                error=last_error,
            )
            if attempt < retries:
                logger.log(
                    "navigation_retry",
                    crop_id=crop_id,
                    engine=engine,
                    url=url,
                    query=query,
                    phase=phase,
                    attempt=attempt + 1,
                    previous_error=last_error,
                )
    return False


def log_parser_outcome(
    *,
    logger: JsonLogger,
    crop_id: str,
    engine: str,
    query: str,
    url: str | None,
    outcome: str,
    reason: str,
    raw_confidence: float | None = None,
) -> None:
    logger.log(
        "parser_outcome",
        crop_id=crop_id,
        engine=engine,
        query=query,
        url=url or "",
        outcome=outcome,
        reason=reason,
        raw_confidence=raw_confidence if raw_confidence is not None else 0.0,
    )


async def capture_failure_artifacts(
    *,
    page: Any,
    persistence: Persistence,
    settings: Settings,
    crop_id: str,
    engine: str,
    failure_key: str,
    payload: dict[str, object],
) -> None:
    logger = _resolved_logger(logger=None, persistence=persistence)
    failure_dir = persistence.artifacts_dir / crop_id / engine / "failures"
    failure_dir.mkdir(parents=True, exist_ok=True)
    screenshot = failure_dir / f"{failure_key}.png"
    html_path = failure_dir / f"{failure_key}.html"
    if settings.save_failure_screenshots:
        try:
            await page.screenshot(path=str(screenshot), full_page=True)
            persistence.save_artifact(job_id=persistence.job_dir.name, crop_id=crop_id, engine=engine, kind="failure_screenshot", path=screenshot, payload=payload)
        except Exception:
            pass
    logger.log("failure_artifacts_captured", crop_id=crop_id, engine=engine, failure_key=failure_key, payload=payload)
    if settings.save_failure_html:
        try:
            html_path.write_text(await page.content(), encoding="utf-8")
            persistence.save_artifact(job_id=persistence.job_dir.name, crop_id=crop_id, engine=engine, kind="failure_html", path=html_path, payload=payload)
        except Exception:
            pass


async def close_page_quietly(page: Any | None) -> None:
    if page is None:
        return
    try:
        await page.close()
    except Exception:
        return


def _resolved_logger(*, logger: JsonLogger | None, persistence: Persistence) -> JsonLogger:
    if logger is not None:
        return logger
    return JsonLogger(persistence.job_dir / "logs" / "job.jsonl")
