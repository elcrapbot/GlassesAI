from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import traceback
from pathlib import Path

from app.benchmarking import compare_benchmark_runs, write_benchmark_summary
from app.browser_validation import write_browser_validation_summary
from app.config import Settings, load_settings
from app.cropper.dedupe import dedupe_crops
from app.cropper.detect import detect_boxes
from app.cropper.filter import keep_box
from app.db import connect_db
from app.engines.amazon_engine import AmazonEngine
from app.engines.base import BaseEngine
from app.engines.china_engine import ChinaEngine
from app.engines.generic_web_engine import GenericWebEngine
from app.engines.ocr_engine import OCREngine
from app.evidence import build_evidence
from app.fusion import fuse_candidates
from app.fusion_explanation import write_fusion_explanation
from app.logging_utils import JsonLogger
from app.models import Candidate, CropEngineOutput, CropPayload, CropRecord, CropResult, EngineRun
from app.persistence import Persistence
from app.query_builder import build_queries
from app.retrieval_funnel import write_retrieval_funnel_summary
from app.scorer import score_candidate
from app.state_manager import STATE_FILENAME
from app.utils.files import allocate_job_id
from app.utils.images import file_phash, save_crop_image


class JobTerminatedError(RuntimeError):
    """Raised when the process receives a termination signal during a job."""


async def run_job(image_path: Path, settings: Settings) -> dict[str, object]:
    """Run the direct execution path without LangGraph orchestration."""
    runtime = build_job_runtime(image_path=image_path, settings=settings)
    job_id = runtime["job_id"]
    connection = runtime["connection"]
    persistence = runtime["persistence"]
    logger = runtime["logger"]
    browser = None

    try:
        logger.log("run_start", job_id=job_id, mode="direct", image_path=str(image_path))
        crop_payloads, engines, browser = await build_crop_payloads(
            image_path=image_path,
            settings=settings,
            job_id=job_id,
            persistence=persistence,
            logger=logger,
        )
        outputs = await run_crop_engines_batch(
            job_id=job_id,
            crop_payloads=crop_payloads,
            engines=engines,
            settings=settings,
            persistence=persistence,
            logger=logger,
            browser=browser,
        )
        all_candidates, crop_results = _fuse_crop_outputs(outputs)
        final = _build_final_result(
            job_id=job_id,
            image_path=image_path,
            crop_payloads=crop_payloads,
            engine_count=len(engines),
            all_candidates=all_candidates,
            crop_results=crop_results,
        )
        logger.log("result_write_start", job_id=job_id, path=str(persistence.job_dir / "final_result.json"))
        result_path = persistence.write_result(final)
        logger.log("result_write_success", job_id=job_id, path=str(result_path))
        validation_path = write_browser_validation_summary(
            persistence.job_dir,
            browser_validation_mode=settings.browser_validation_mode,
        )
        funnel_path = write_retrieval_funnel_summary(persistence.job_dir)
        fusion_path = write_fusion_explanation(persistence.job_dir, all_candidates)
        benchmark_path = write_benchmark_summary(persistence.job_dir)
        logger.log(
            "browser_validation_summary_written",
            job_id=job_id,
            path=str(validation_path),
            browser_validation_mode=settings.browser_validation_mode,
        )
        logger.log("retrieval_funnel_summary_written", job_id=job_id, path=str(funnel_path))
        logger.log("fusion_explanation_written", job_id=job_id, path=str(fusion_path))
        logger.log("benchmark_summary_written", job_id=job_id, path=str(benchmark_path))
        success = persistence.finalize_job_success(
            job_id=job_id,
            source_image=str(image_path),
            final_result_path=result_path,
            browser_validation_summary_path=validation_path,
        )
        logger.log("terminal_status_update", job_id=job_id, status="completed", completed_at=success["completed_at"])
        logger.log(
            "job_completed",
            job_id=job_id,
            num_crops=len(crop_payloads),
            num_candidates=len(all_candidates),
            browser_validation_summary=str(validation_path),
            browser_validation_mode=settings.browser_validation_mode,
        )
        return final
    except BaseException as exc:
        logger.log(
            "exception_caught",
            job_id=job_id,
            mode="direct",
            stage="direct_mode",
            error=type(exc).__name__,
            error_message=str(exc),
        )
        validation_path = write_browser_validation_summary(
            persistence.job_dir,
            browser_validation_mode=settings.browser_validation_mode,
        )
        funnel_path = write_retrieval_funnel_summary(persistence.job_dir)
        fusion_path = write_fusion_explanation(persistence.job_dir, locals().get("all_candidates", []))
        benchmark_path = write_benchmark_summary(persistence.job_dir)
        logger.log("retrieval_funnel_summary_written", job_id=job_id, path=str(funnel_path))
        logger.log("fusion_explanation_written", job_id=job_id, path=str(fusion_path))
        logger.log("benchmark_summary_written", job_id=job_id, path=str(benchmark_path))
        failure = persistence.finalize_job_failure(
            job_id=job_id,
            source_image=str(image_path),
            mode="direct",
            stage="direct_mode",
            error=exc,
            traceback_text="".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
            last_state_summary_path=_existing_state_summary_path(persistence.job_dir),
            browser_validation_summary_path=validation_path,
        )
        logger.log(
            "failure_finalized",
            job_id=job_id,
            mode="direct",
            stage="direct_mode",
            error=type(exc).__name__,
            failure_summary=str(persistence.job_dir / "failure_summary.json"),
            traceback_path=failure["traceback_path"],
            last_known_state_summary_path=failure["last_known_state_summary_path"],
            browser_validation_summary_path=failure["browser_validation_summary_path"],
        )
        logger.log("terminal_status_update", job_id=job_id, status="failed", failed_at=failure["failed_at"])
        raise
    finally:
        await close_job_runtime(connection=connection, browser=browser)


def build_job_runtime(*, image_path: Path, settings: Settings) -> dict[str, object]:
    """Create per-job runtime handles and initialize durable job metadata."""
    job_id = allocate_job_id(image_path, settings.output_dir)
    job_dir = settings.output_dir / job_id
    runtime = open_job_runtime(job_id=job_id, source_image=str(image_path), settings=settings, job_dir=job_dir)
    persistence = runtime["persistence"]
    logger = runtime["logger"]
    persistence.save_job(job_id=job_id, source_image=str(image_path), status="running")
    logger.log("job_started", job_id=job_id, source_image=str(image_path))
    return runtime


def resume_job_runtime(*, job_id: str, source_image: str, settings: Settings, job_dir: Path | None = None) -> dict[str, object]:
    """Reopen durable job resources for a previously created job directory."""
    runtime = open_job_runtime(job_id=job_id, source_image=source_image, settings=settings, job_dir=job_dir)
    persistence = runtime["persistence"]
    logger = runtime["logger"]
    persistence.save_job(job_id=job_id, source_image=source_image, status="running")
    logger.log("job_resumed", job_id=job_id, source_image=source_image)
    return runtime


def open_job_runtime(*, job_id: str, source_image: str, settings: Settings, job_dir: Path | None = None) -> dict[str, object]:
    """Open durable job resources without changing job lifecycle state."""
    del source_image
    resolved_job_dir = job_dir or (settings.output_dir / job_id)
    connection = connect_db(settings.sqlite_path)
    persistence = Persistence(connection, resolved_job_dir)
    logger = JsonLogger(resolved_job_dir / "logs" / "job.jsonl")
    return {
        "job_id": job_id,
        "job_dir": resolved_job_dir,
        "connection": connection,
        "persistence": persistence,
        "logger": logger,
    }


async def close_job_runtime(*, connection, browser) -> None:
    if browser is not None:
        await browser.close()
    connection.close()


def _existing_state_summary_path(job_dir: Path) -> Path | None:
    path = job_dir / STATE_FILENAME
    return path if path.exists() else None


def build_crops(*, image_path: Path, settings: Settings, persistence: Persistence) -> list[CropRecord]:
    """Detect, filter, save, and dedupe crop images for a source image."""
    boxes = detect_boxes(image_path)
    crops: list[CropRecord] = []
    for index, box in enumerate(boxes):
        keep, quality_score = keep_box(image_path, box, settings)
        if not keep:
            continue
        crop_id = f"crop_{index:03d}"
        crop_path = persistence.crops_dir / f"{crop_id}.jpg"
        width, height = save_crop_image(image_path, box, crop_path)
        crops.append(
            CropRecord(
                crop_id=crop_id,
                image_path=str(crop_path),
                box=box,
                width=width,
                height=height,
                quality_score=quality_score,
                phash=file_phash(crop_path),
                source="detector",
            )
        )
    return dedupe_crops(crops, settings)


def enabled_engines(settings: Settings) -> list[BaseEngine]:
    engines: list[BaseEngine] = []
    if settings.enable_ocr_engine and settings.ocr_enabled:
        engines.append(OCREngine())
    if settings.enable_amazon_engine:
        engines.append(AmazonEngine())
    if settings.enable_china_engine:
        engines.append(ChinaEngine())
    if settings.enable_generic_web_engine:
        engines.append(GenericWebEngine())
    return engines


async def launch_browser_if_needed(
    *,
    engines: list[BaseEngine],
    settings: Settings,
    logger: JsonLogger | None = None,
    job_id: str | None = None,
    job_dir: Path | None = None,
):
    executable_candidates = _browser_executable_candidates(settings)
    selected_launch_config: dict[str, object] | None = None
    if settings.test_mode or settings.no_network:
        _log_browser_launch(
            logger=logger,
            outcome="skipped",
            reason="network_disabled" if settings.no_network else "test_mode",
            executable_path=executable_candidates[0] if executable_candidates else None,
            job_id=job_id,
            engine_count=len(engines),
        )
        return None
    if not any(engine.name != "ocr_engine" for engine in engines):
        _log_browser_launch(
            logger=logger,
            outcome="skipped",
            reason="no_browser_engines_enabled",
            executable_path=executable_candidates[0] if executable_candidates else None,
            job_id=job_id,
            engine_count=len(engines),
        )
        return None
    try:
        from playwright.async_api import async_playwright
    except Exception as exc:
        _log_browser_launch(
            logger=logger,
            outcome="failed",
            reason="playwright_import_failed",
            executable_path=executable_candidates[0] if executable_candidates else None,
            job_id=job_id,
            engine_count=len(engines),
            error=type(exc).__name__,
        )
        return None
    playwright = None
    browser = None
    launch_errors: list[tuple[str | None, str, str]] = []
    launch_diagnostics: list[dict[str, object]] = []
    try:
        playwright = await async_playwright().start()
        for executable_path, profile in _launch_attempts(settings, executable_candidates):
            launch_config = _launch_config(
                settings=settings,
                executable_path=executable_path,
                profile=profile,
            )
            _log_browser_launch_attempt(
                logger=logger,
                job_id=job_id,
                launch_config=launch_config,
                engine_count=len(engines),
            )
            try:
                browser = await playwright.chromium.launch(**launch_config["launch_kwargs"])
            except Exception as exc:
                launch_errors.append((executable_path, str(profile["name"]), type(exc).__name__))
                launch_diagnostics.append(
                    _browser_launch_diagnostic(
                        launch_config=launch_config,
                        error=exc,
                    )
                )
                _log_browser_launch_attempt_result(
                    logger=logger,
                    job_id=job_id,
                    launch_config=launch_config,
                    outcome="failed",
                    error=type(exc).__name__,
                    error_message=str(exc),
                )
                continue
            selected_launch_config = launch_config
            _log_browser_launch_attempt_result(
                logger=logger,
                job_id=job_id,
                launch_config=launch_config,
                outcome="ready",
                error="",
                error_message="",
            )
            browser._swarm_playwright = playwright  # type: ignore[attr-defined]
            original_close = browser.close

            async def close_wrapper():
                await original_close()
                await playwright.stop()

            browser.close = close_wrapper  # type: ignore[method-assign]
            _log_browser_launch(
                logger=logger,
                outcome="ready",
                reason="browser_launch_succeeded",
                executable_path=executable_path,
                job_id=job_id,
                engine_count=len(engines),
                launch_config={
                    "browser_type": selected_launch_config["browser_type"],
                    "channel": selected_launch_config["channel"],
                    "headless": selected_launch_config["headless"],
                    "args": selected_launch_config["args"],
                    "env_overrides": selected_launch_config["env_overrides"],
                    "timeout_ms": selected_launch_config["timeout_ms"],
                    "profile_name": selected_launch_config["profile_name"],
                },
            )
            return browser
    except Exception as exc:
        launch_errors.append((executable_candidates[0] if executable_candidates else None, "playwright_start", type(exc).__name__))
    finally:
        try:
            if playwright is not None and browser is None:
                await playwright.stop()
        except Exception:
            pass
    error_summary = ",".join(
        f"{path or 'default'}:{profile}:{error}" for path, profile, error in launch_errors[:6]
    )
    diagnostics_path = _write_browser_launch_diagnostics(
        job_dir=job_dir,
        job_id=job_id,
        diagnostics=launch_diagnostics,
    )
    _log_browser_launch(
        logger=logger,
        outcome="failed",
        reason="browser_launch_failed",
        executable_path=executable_candidates[0] if executable_candidates else None,
        job_id=job_id,
        engine_count=len(engines),
        error=error_summary,
        error_message=launch_diagnostics[0]["error_message"] if launch_diagnostics else "",
        diagnostics_path=str(diagnostics_path) if diagnostics_path is not None else "",
    )
    return None


def _browser_executable_candidates(settings: Settings) -> list[str | None]:
    candidates: list[str | None] = []
    explicit = os.getenv("PLAYWRIGHT_EXECUTABLE_PATH")
    managed = _playwright_managed_chromium_path()
    system_paths = [
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ]
    if explicit and Path(explicit).exists():
        candidates.append(explicit)
    candidates.append(None)
    if settings.browser_validation_mode and managed:
        candidates.append(managed)
    for candidate in system_paths:
        if Path(candidate).exists():
            candidates.append(candidate)
    if managed and managed not in candidates:
        candidates.append(managed)
    deduped: list[str | None] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = candidate or "<default>"
        if key in seen:
            continue
        seen.add(key)
        deduped.append(candidate)
    return deduped


def _playwright_managed_chromium_path() -> str | None:
    cache_root = Path.home() / ".cache" / "ms-playwright"
    if not cache_root.exists():
        return None
    matches = sorted(cache_root.glob("chromium-*/chrome-linux64/chrome"))
    for match in reversed(matches):
        if match.exists():
            return str(match)
    return None


def _launch_profiles(settings: Settings) -> list[dict[str, object]]:
    base = [
        "--no-sandbox",
        "--disable-setuid-sandbox",
        "--disable-dev-shm-usage",
        "--disable-gpu",
    ]
    profiles: list[dict[str, object]] = [
        {"name": "playwright_default", "args": tuple()},
        {"name": "baseline", "args": tuple(base)},
        {"name": "single_process", "args": tuple(base + ["--single-process"])},
        {"name": "zygote_off", "args": tuple(base + ["--no-zygote"])},
    ]
    if settings.browser_validation_mode:
        profiles.insert(0, {"name": "validation_minimal", "args": tuple(base + ["--disable-background-networking"])})
    return profiles


def _launch_attempts(settings: Settings, executable_candidates: list[str | None]) -> list[tuple[str | None, dict[str, object]]]:
    attempts: list[tuple[str | None, dict[str, object]]] = []
    for executable_path in executable_candidates:
        for profile in _launch_profiles(settings):
            attempts.append((executable_path, profile))
    return attempts


def _launch_config(*, settings: Settings, executable_path: str | None, profile: dict[str, object]) -> dict[str, object]:
    args = list(profile["args"]) if isinstance(profile.get("args"), tuple | list) else []
    launch_kwargs: dict[str, object] = {"headless": settings.headless}
    if executable_path is not None:
        launch_kwargs["executable_path"] = executable_path
    if args:
        launch_kwargs["args"] = args
    return {
        "browser_type": "chromium",
        "channel": "",
        "headless": settings.headless,
        "executable_path": executable_path or "",
        "args": args,
        "env_overrides": {},
        "timeout_ms": 0,
        "profile_name": str(profile["name"]),
        "launch_kwargs": launch_kwargs,
    }


def _log_browser_launch_attempt(
    *,
    logger: JsonLogger | None,
    job_id: str | None,
    launch_config: dict[str, object],
    engine_count: int,
) -> None:
    if logger is None:
        return
    logger.log(
        "browser_launch_attempt",
        job_id=job_id or "",
        browser_type=launch_config["browser_type"],
        channel=launch_config["channel"],
        headless=launch_config["headless"],
        executable_path=launch_config["executable_path"],
        args=launch_config["args"],
        env_overrides=launch_config["env_overrides"],
        timeout_ms=launch_config["timeout_ms"],
        engine_count=engine_count,
        profile_name=launch_config["profile_name"],
    )


def _log_browser_launch_attempt_result(
    *,
    logger: JsonLogger | None,
    job_id: str | None,
    launch_config: dict[str, object],
    outcome: str,
    error: str,
    error_message: str,
) -> None:
    if logger is None:
        return
    logger.log(
        "browser_launch_attempt_result",
        job_id=job_id or "",
        browser_type=launch_config["browser_type"],
        channel=launch_config["channel"],
        headless=launch_config["headless"],
        executable_path=launch_config["executable_path"],
        args=launch_config["args"],
        env_overrides=launch_config["env_overrides"],
        timeout_ms=launch_config["timeout_ms"],
        profile_name=launch_config["profile_name"],
        outcome=outcome,
        error=error,
        error_message=error_message,
    )


async def build_crop_payloads(
    *,
    image_path: Path,
    settings: Settings,
    job_id: str,
    persistence: Persistence,
    logger: JsonLogger,
) -> tuple[list[CropPayload], list[BaseEngine], object]:
    crops = build_crops(image_path=image_path, settings=settings, persistence=persistence)
    crop_payloads: list[CropPayload] = []
    for crop in crops:
        evidence, queries = _collect_crop_payload(crop=crop, persistence=persistence, settings=settings)
        persistence.save_crop(job_id=job_id, crop=crop)
        crop_payloads.append((crop, evidence, queries))
        logger.log("crop_ready", crop_id=crop.crop_id, query_count=len(queries))
    engines = enabled_engines(settings)
    browser = await launch_browser_if_needed(
        engines=engines,
        settings=settings,
        logger=logger,
        job_id=job_id,
        job_dir=persistence.job_dir,
    )
    return crop_payloads, engines, browser


async def run_browser_probe(settings: Settings) -> dict[str, object]:
    probe_dir = settings.output_dir / "browser_probe"
    probe_dir.mkdir(parents=True, exist_ok=True)
    logger = JsonLogger(probe_dir / "logs" / "job.jsonl")
    browser = await launch_browser_if_needed(
        engines=[GenericWebEngine()],
        settings=settings,
        logger=logger,
        job_id="browser_probe",
        job_dir=probe_dir,
    )
    result: dict[str, object] = {
        "job_id": "browser_probe",
        "success": False,
        "url": "data:text/html,<html><body><h1>probe ok</h1></body></html>",
        "diagnostics_path": str(probe_dir / "artifacts" / "runtime" / "browser_launch" / "launch_diagnostics.json"),
        "selected_launch_config": {},
    }
    try:
        if browser is None:
            result["reason"] = "browser_launch_failed"
        else:
            page = await browser.new_page()
            await page.goto(str(result["url"]), wait_until="domcontentloaded")
            result["success"] = True
            result["title"] = await page.title()
            result["content_snippet"] = (await page.content())[:200]
            await page.close()
    except Exception as exc:
        result["reason"] = type(exc).__name__
        result["error_message"] = str(exc)
    finally:
        if browser is not None:
            await browser.close()
    result_path = probe_dir / "browser_probe_result.json"
    launch_summary = _latest_browser_launch_event(probe_dir / "logs" / "job.jsonl")
    if launch_summary:
        result["selected_launch_config"] = {
            "executable_path": launch_summary.get("executable_path", ""),
            "launch_config": launch_summary.get("launch_config", {}),
        }
    result_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    logger.log("browser_probe_completed", **result)
    return result


def _latest_browser_launch_event(log_path: Path) -> dict[str, object]:
    if not log_path.exists():
        return {}
    for line in reversed(log_path.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict) and payload.get("event") == "browser_launch":
            return payload
    return {}


def _log_browser_launch(
    *,
    logger: JsonLogger | None,
    outcome: str,
    reason: str,
    executable_path: str | None,
    job_id: str | None,
    engine_count: int,
    error: str = "",
    error_message: str = "",
    diagnostics_path: str = "",
    launch_config: dict[str, object] | None = None,
) -> None:
    if logger is None:
        return
    logger.log(
        "browser_launch",
        job_id=job_id or "",
        outcome=outcome,
        reason=reason,
        executable_path=executable_path or "",
        engine_count=engine_count,
        error=error,
        error_message=error_message,
        diagnostics_path=diagnostics_path,
        launch_config=launch_config or {},
    )


def _browser_launch_diagnostic(
    *,
    launch_config: dict[str, object],
    error: BaseException,
) -> dict[str, object]:
    return {
        "browser_type": launch_config["browser_type"],
        "channel": launch_config["channel"],
        "headless": launch_config["headless"],
        "executable_path": launch_config["executable_path"],
        "args": launch_config["args"],
        "env_overrides": launch_config["env_overrides"],
        "timeout_ms": launch_config["timeout_ms"],
        "profile_name": launch_config["profile_name"],
        "error_type": type(error).__name__,
        "error_message": str(error),
        "error_repr": repr(error),
        "error_args": [str(item) for item in getattr(error, "args", ())],
    }


def _write_browser_launch_diagnostics(
    *,
    job_dir: Path | None,
    job_id: str | None,
    diagnostics: list[dict[str, object]],
) -> Path | None:
    if job_dir is None or not diagnostics:
        return None
    artifact_dir = job_dir / "artifacts" / "runtime" / "browser_launch"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    path = artifact_dir / "launch_diagnostics.json"
    path.write_text(
        json.dumps(
            {
                "job_id": job_id or "",
                "attempt_count": len(diagnostics),
                "attempts": diagnostics,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return path


async def run_crop_engines_batch(
    *,
    job_id: str,
    crop_payloads: list[CropPayload],
    engines: list[BaseEngine],
    settings: Settings,
    persistence: Persistence,
    logger: JsonLogger,
    browser,
) -> list[CropEngineOutput]:
    semaphore = asyncio.Semaphore(settings.worker_count)
    tasks = [
        _run_crop_engines(
            job_id=job_id,
            crop=crop,
            evidence=evidence,
            queries=queries,
            engines=engines,
            settings=settings,
            persistence=persistence,
            logger=logger,
            browser=browser,
            semaphore=semaphore,
        )
        for crop, evidence, queries in crop_payloads
    ]
    return await asyncio.gather(*tasks)


def build_top_products(candidates: list[Candidate]) -> list[dict[str, object]]:
    return [candidate.as_dict() for candidate in fuse_candidates(candidates)[:10]]


async def _run_crop_engines(
    *,
    job_id: str,
    crop: CropRecord,
    evidence,
    queries,
    engines: list[BaseEngine],
    settings: Settings,
    persistence: Persistence,
    logger: JsonLogger,
    browser,
    semaphore: asyncio.Semaphore,
):
    candidates: list[Candidate] = []
    logger.log("crop_start", job_id=job_id, crop_id=crop.crop_id, engine_count=len(engines), query_count=len(queries))

    async def run_engine(engine: BaseEngine) -> list[Candidate]:
        async with semaphore:
            logger.log("engine_start", job_id=job_id, crop_id=crop.crop_id, engine=engine.name, query_count=len(queries))
            try:
                items = await engine.search_crop(crop, evidence, queries, settings, persistence, browser)
                persistence.save_engine_run(EngineRun(job_id=job_id, crop_id=crop.crop_id, engine=engine.name, status="ok", query_count=len(queries)))
                logger.log("engine_ok", crop_id=crop.crop_id, engine=engine.name, candidate_count=len(items))
                logger.log("engine_end", job_id=job_id, crop_id=crop.crop_id, engine=engine.name, status="ok", candidate_count=len(items))
                return items
            except Exception as exc:
                persistence.save_engine_run(EngineRun(job_id=job_id, crop_id=crop.crop_id, engine=engine.name, status="failed", query_count=len(queries), message=type(exc).__name__))
                logger.log("engine_failed", crop_id=crop.crop_id, engine=engine.name, error=type(exc).__name__)
                logger.log("engine_end", job_id=job_id, crop_id=crop.crop_id, engine=engine.name, status="failed", error=type(exc).__name__)
                return []

    results = await asyncio.gather(*(run_engine(engine) for engine in engines))
    for engine_candidates in results:
        for candidate in engine_candidates:
            persistence.save_candidate(job_id=job_id, candidate=candidate)
            candidates.append(candidate)
    logger.log("crop_end", job_id=job_id, crop_id=crop.crop_id, candidate_count=len(candidates))
    return crop, evidence, queries, candidates


def _collect_crop_payload(*, crop: CropRecord, persistence: Persistence, settings: Settings):
    """Build and persist evidence/query inputs for one crop."""
    evidence = build_evidence(crop)
    persistence.save_evidence(evidence)
    queries = build_queries(evidence, settings)
    return evidence, queries


def _fuse_crop_outputs(outputs: list[CropEngineOutput]) -> tuple[list[Candidate], list[CropResult]]:
    all_candidates: list[Candidate] = []
    crop_results: list[CropResult] = []
    for crop, evidence, queries, candidates in outputs:
        scored = [score_candidate(candidate, evidence, crop_path=crop.image_path) for candidate in candidates]
        fused = fuse_candidates(scored)
        all_candidates.extend(fused)
        crop_results.append(_build_crop_result(crop=crop, evidence=evidence, queries=queries, candidates=fused))
    return all_candidates, crop_results


def _build_crop_result(*, crop: CropRecord, evidence, queries, candidates: list[Candidate]) -> CropResult:
    return CropResult(
        crop=crop.as_dict(),
        evidence=evidence.as_dict(),
        queries=[query.as_dict() for query in queries],
        candidates=[candidate.as_dict() for candidate in candidates],
        best_candidate=candidates[0].as_dict() if candidates else None,
    )


def _build_final_result(
    *,
    job_id: str,
    image_path: Path,
    crop_payloads: list[CropPayload],
    engine_count: int,
    all_candidates: list[Candidate],
    crop_results: list[CropResult],
) -> dict[str, object]:
    return {
        "job_id": job_id,
        "source_image": str(image_path),
        "num_crops": len(crop_payloads),
        "num_queries": sum(len(queries) for _, _, queries in crop_payloads),
        "num_engine_runs": len(crop_payloads) * engine_count,
        "num_candidates": len(all_candidates),
        "top_products": build_top_products(all_candidates),
        "crop_results": [result.as_dict() for result in crop_results],
    }


def install_termination_signal_handlers() -> dict[int, object]:
    previous: dict[int, object] = {}

    def handler(signum, _frame):
        raise JobTerminatedError(f"terminated_by_signal:{signal.Signals(signum).name}")

    for signum in (signal.SIGINT, signal.SIGTERM):
        previous[signum] = signal.getsignal(signum)
        signal.signal(signum, handler)
    return previous


def restore_termination_signal_handlers(previous: dict[int, object]) -> None:
    for signum, handler in previous.items():
        signal.signal(signum, handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Local-first multi-engine product swarm")
    parser.add_argument("--image", help="Path to source image")
    parser.add_argument("--use-langgraph", action="store_true", help="Run the swarm through the LangGraph orchestrator")
    parser.add_argument("--browser-validate", action="store_true", help="Run with bounded browser-validation tracing enabled")
    parser.add_argument("--browser-probe", action="store_true", help="Run the internal browser probe using the production launch helper")
    parser.add_argument("--resume-job", help="Resume a LangGraph job from its saved state")
    parser.add_argument("--review-packet", help="Apply a review packet action and resume the job")
    parser.add_argument("--compare-benchmark", nargs=2, metavar=("BASELINE_JOB", "CANDIDATE_JOB"), help="Compare two benchmark_summary.json artifacts by job id")
    args = parser.parse_args()
    settings = load_settings()
    if args.browser_validate:
        settings.browser_validation_mode = True
        settings.browser_debug_mode = True
        settings.worker_count = min(settings.worker_count, 1)
        settings.max_pages_per_query = min(settings.max_pages_per_query, 2)
    previous_handlers = install_termination_signal_handlers()
    try:
        if args.review_packet:
            from app.langgraph_runner import apply_review_and_resume

            result = asyncio.run(apply_review_and_resume(Path(args.review_packet).expanduser(), settings))
        elif args.browser_probe:
            result = asyncio.run(run_browser_probe(settings))
        elif args.resume_job:
            from app.langgraph_runner import resume_langgraph_job

            result = asyncio.run(resume_langgraph_job(args.resume_job, settings))
        elif args.compare_benchmark:
            baseline_job, candidate_job = args.compare_benchmark
            comparison_path = compare_benchmark_runs(settings.output_dir, baseline_job, candidate_job)
            result = json.loads(comparison_path.read_text(encoding="utf-8"))
        else:
            if not args.image:
                parser.error("--image is required unless --resume-job or --review-packet is used")
            image_path = Path(args.image).expanduser()
            if args.use_langgraph or settings.langgraph_enabled:
                from app.langgraph_runner import run_langgraph_job

                result = asyncio.run(run_langgraph_job(image_path, settings))
            else:
                result = asyncio.run(run_job(image_path, settings))
        print(result)
    finally:
        restore_termination_signal_handlers(previous_handlers)


if __name__ == "__main__":
    main()
