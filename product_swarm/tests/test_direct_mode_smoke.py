from __future__ import annotations

import asyncio
import json
import shutil
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

from app.config import Settings
from app.engines.base import BaseEngine
from app.main import (
    _browser_executable_candidates,
    launch_browser_if_needed,
    run_browser_probe,
    run_job,
)
from app.models import Candidate, CropRecord
from PIL import Image, ImageDraw


def test_direct_mode_smoke_writes_outputs(tmp_path: Path, monkeypatch) -> None:
    source_image = _make_source_image(tmp_path / "source.png")
    settings = _make_settings(tmp_path)
    monkeypatch.setattr("app.main.build_crops", _build_stub_crops(source_image))
    monkeypatch.setattr("app.main.enabled_engines", lambda _settings: [FixtureEngine()])

    result = asyncio.run(run_job(source_image, settings))

    job_dir = settings.output_dir / str(result["job_id"])
    assert job_dir.exists()
    assert (job_dir / "crops").exists()
    assert (job_dir / "artifacts").exists()
    assert (job_dir / "logs").exists()
    assert (job_dir / "evidence").exists()
    assert (job_dir / "final_result.json").exists()
    assert (job_dir / "browser_validation_summary.json").exists()
    assert (job_dir / "logs" / "job.jsonl").exists()
    payload = json.loads((job_dir / "final_result.json").read_text(encoding="utf-8"))
    assert payload["job_id"] == result["job_id"]
    assert payload["num_crops"] == 1
    assert payload["num_candidates"] == 1
    assert len(payload["top_products"]) == 1
    validation_payload = json.loads((job_dir / "browser_validation_summary.json").read_text(encoding="utf-8"))
    assert validation_payload["job_id"] == result["job_id"]
    log_text = (job_dir / "logs" / "job.jsonl").read_text(encoding="utf-8")
    assert "result_write_start" in log_text
    assert "result_write_success" in log_text
    assert "terminal_status_update" in log_text
    connection = sqlite3.connect(settings.sqlite_path)
    try:
        row = connection.execute("select status, completed_at from jobs where job_id = ?", (result["job_id"],)).fetchone()
    finally:
        connection.close()
    assert row is not None
    assert row[0] == "completed"
    assert row[1]


def test_direct_mode_unique_job_ids_for_repeat_runs(tmp_path: Path, monkeypatch) -> None:
    source_image = _make_source_image(tmp_path / "source.png")
    settings = _make_settings(tmp_path)
    monkeypatch.setattr("app.main.build_crops", _build_stub_crops(source_image))
    monkeypatch.setattr("app.main.enabled_engines", lambda _settings: [FixtureEngine()])

    first = asyncio.run(run_job(source_image, settings))
    second = asyncio.run(run_job(source_image, settings))

    assert first["job_id"] != second["job_id"]
    assert (settings.output_dir / str(first["job_id"])).exists()
    assert (settings.output_dir / str(second["job_id"])).exists()


def test_direct_mode_no_crash_without_optional_integrations(tmp_path: Path, monkeypatch) -> None:
    source_image = _make_source_image(tmp_path / "source.png")
    settings = _make_settings(
        tmp_path,
        test_mode=False,
        no_network=True,
        enable_amazon_engine=True,
        enable_china_engine=True,
        enable_generic_web_engine=True,
        enable_ocr_engine=True,
    )
    monkeypatch.setattr("app.main.build_crops", _build_stub_crops(source_image))

    result = asyncio.run(run_job(source_image, settings))

    job_dir = settings.output_dir / str(result["job_id"])
    assert result["num_crops"] == 1
    assert result["num_engine_runs"] == 4
    assert (job_dir / "final_result.json").exists()
    assert (job_dir / "artifacts").exists()
    assert (job_dir / "logs" / "job.jsonl").exists()
    log_text = (job_dir / "logs" / "job.jsonl").read_text(encoding="utf-8")
    assert '"event": "browser_launch"' in log_text
    assert '"reason": "network_disabled"' in log_text


def test_launch_browser_logs_failed_launch(tmp_path: Path, monkeypatch) -> None:
    settings = _make_settings(tmp_path, test_mode=False, no_network=False)
    logger_path = tmp_path / "job.jsonl"
    from app.logging_utils import JsonLogger

    logger = JsonLogger(logger_path)

    class FakePlaywright:
        class Chromium:
            async def launch(self, **kwargs):
                del kwargs
                raise RuntimeError("launch_boom")

        chromium = Chromium()

        async def stop(self) -> None:
            return None

    class FakeAsyncPlaywright:
        async def start(self):
            return FakePlaywright()

    fake_module = SimpleNamespace(async_playwright=lambda: FakeAsyncPlaywright())
    monkeypatch.setitem(sys.modules, "playwright.async_api", fake_module)

    result = asyncio.run(launch_browser_if_needed(engines=[FixtureEngine()], settings=settings, logger=logger, job_id="job-1"))
    assert result is None
    log_text = logger_path.read_text(encoding="utf-8")
    assert '"event": "browser_launch"' in log_text
    assert '"reason": "browser_launch_failed"' in log_text
    assert '"error": "RuntimeError"' in log_text
    assert '"error_message": "launch_boom"' in log_text


def test_launch_browser_success_keeps_playwright_alive_until_browser_close(tmp_path: Path, monkeypatch) -> None:
    settings = _make_settings(tmp_path, test_mode=False, no_network=False)
    logger_path = tmp_path / "job.jsonl"
    from app.logging_utils import JsonLogger

    logger = JsonLogger(logger_path)
    state = {"stop_calls": 0, "close_calls": 0}

    class FakeBrowser:
        async def close(self) -> None:
            state["close_calls"] += 1

    class FakePlaywright:
        class Chromium:
            async def launch(self, **kwargs):
                del kwargs
                return FakeBrowser()

        chromium = Chromium()

        async def stop(self) -> None:
            state["stop_calls"] += 1

    class FakeAsyncPlaywright:
        async def start(self):
            return FakePlaywright()

    fake_module = SimpleNamespace(async_playwright=lambda: FakeAsyncPlaywright())
    monkeypatch.setitem(sys.modules, "playwright.async_api", fake_module)

    browser = asyncio.run(
        launch_browser_if_needed(
            engines=[FixtureEngine()],
            settings=settings,
            logger=logger,
            job_id="job-2",
            job_dir=tmp_path,
        )
    )
    assert browser is not None
    assert state["stop_calls"] == 0

    asyncio.run(browser.close())
    assert state["close_calls"] == 1
    assert state["stop_calls"] == 1


def test_browser_validation_prefers_playwright_managed_chromium(tmp_path: Path, monkeypatch) -> None:
    settings = _make_settings(tmp_path, test_mode=False, no_network=False, browser_validation_mode=True)
    managed = tmp_path / "managed-chromium"
    custom = tmp_path / "custom-browser"
    managed.write_text("", encoding="utf-8")
    custom.write_text("", encoding="utf-8")
    monkeypatch.setattr("app.main._playwright_managed_chromium_path", lambda: str(managed))
    monkeypatch.setenv("PLAYWRIGHT_EXECUTABLE_PATH", str(custom))

    candidates = _browser_executable_candidates(settings)

    assert candidates[0] == str(custom)
    assert str(managed) in candidates
    assert None in candidates


def test_browser_probe_writes_success_result(tmp_path: Path, monkeypatch) -> None:
    settings = _make_settings(tmp_path, test_mode=False, no_network=False)

    class FakePage:
        async def goto(self, url: str, wait_until: str) -> None:
            del url, wait_until

        async def title(self) -> str:
            return "probe ok"

        async def content(self) -> str:
            return "<html><body><h1>probe ok</h1></body></html>"

        async def close(self) -> None:
            return None

    class FakeBrowser:
        async def new_page(self):
            return FakePage()

        async def close(self) -> None:
            return None

    async def fake_launch_browser_if_needed(*, engines, settings, logger, job_id, job_dir):
        del engines, settings, logger, job_id, job_dir
        return FakeBrowser()

    monkeypatch.setattr("app.main.launch_browser_if_needed", fake_launch_browser_if_needed)

    result = asyncio.run(run_browser_probe(settings))

    assert result["success"] is True
    probe_path = settings.output_dir / "browser_probe" / "browser_probe_result.json"
    assert probe_path.exists()
    payload = json.loads(probe_path.read_text(encoding="utf-8"))
    assert payload["success"] is True
    assert payload["title"] == "probe ok"
    assert "selected_launch_config" in payload
    assert payload["selected_launch_config"] == {}


def test_browser_probe_writes_failure_result(tmp_path: Path, monkeypatch) -> None:
    settings = _make_settings(tmp_path, test_mode=False, no_network=False)

    async def fake_launch_browser_if_needed(*, engines, settings, logger, job_id, job_dir):
        del engines, settings, logger, job_id, job_dir
        return None

    monkeypatch.setattr("app.main.launch_browser_if_needed", fake_launch_browser_if_needed)

    result = asyncio.run(run_browser_probe(settings))

    assert result["success"] is False
    assert result["reason"] == "browser_launch_failed"
    probe_path = settings.output_dir / "browser_probe" / "browser_probe_result.json"
    payload = json.loads(probe_path.read_text(encoding="utf-8"))
    assert payload["success"] is False


def test_direct_mode_failure_marks_job_failed_and_writes_summary(tmp_path: Path, monkeypatch) -> None:
    source_image = _make_source_image(tmp_path / "source.png")
    settings = _make_settings(tmp_path)

    async def raising_build_crop_payloads(*, image_path, settings, job_id, persistence, logger):
        del image_path, settings, job_id, persistence, logger
        raise RuntimeError("boom_direct")

    monkeypatch.setattr("app.main.build_crop_payloads", raising_build_crop_payloads)

    try:
        asyncio.run(run_job(source_image, settings))
    except RuntimeError as exc:
        assert str(exc) == "boom_direct"
    else:
        raise AssertionError("expected direct-mode failure")

    job_dirs = sorted(path for path in settings.output_dir.iterdir() if path.is_dir())
    assert len(job_dirs) == 1
    job_dir = job_dirs[0]
    failure_payload = json.loads((job_dir / "failure_summary.json").read_text(encoding="utf-8"))
    assert failure_payload["mode"] == "direct"
    assert failure_payload["stage"] == "direct_mode"
    assert failure_payload["error_type"] == "RuntimeError"
    assert failure_payload["error_message"] == "boom_direct"
    assert failure_payload["traceback_path"].endswith("artifacts/runtime/failures/traceback.txt")
    assert Path(failure_payload["traceback_path"]).exists()
    assert failure_payload["last_known_state_summary_path"] is None
    log_text = (job_dir / "logs" / "job.jsonl").read_text(encoding="utf-8")
    assert "failure_finalized" in log_text
    assert "terminal_status_update" in log_text

    connection = sqlite3.connect(settings.sqlite_path)
    try:
        row = connection.execute("select status, failed_at from jobs").fetchone()
    finally:
        connection.close()
    assert row is not None
    assert row[0] == "failed"
    assert row[1]


def test_browser_backed_failure_finalizes_cleanly(tmp_path: Path, monkeypatch) -> None:
    source_image = _make_source_image(tmp_path / "source.png")
    settings = _make_settings(
        tmp_path,
        test_mode=False,
        no_network=False,
        enable_amazon_engine=True,
        enable_china_engine=False,
        enable_generic_web_engine=False,
        enable_ocr_engine=False,
    )
    monkeypatch.setattr("app.main.build_crops", _build_stub_crops(source_image))

    class FakeBrowser:
        async def close(self) -> None:
            return None

    async def fake_launch_browser_if_needed(*, engines, settings, logger, job_id, job_dir):
        del engines, settings, logger, job_id, job_dir
        return FakeBrowser()

    monkeypatch.setattr("app.main.launch_browser_if_needed", fake_launch_browser_if_needed)

    class BrowserRunInterrupted(BaseException):
        pass

    async def raising_run_crop_engines_batch(*, job_id, crop_payloads, engines, settings, persistence, logger, browser):
        del job_id, crop_payloads, engines, settings, persistence, logger, browser
        raise BrowserRunInterrupted("terminated_by_signal:SIGTERM")

    monkeypatch.setattr("app.main.enabled_engines", lambda _settings: [FixtureEngine()])
    monkeypatch.setattr("app.main.run_crop_engines_batch", raising_run_crop_engines_batch)

    try:
        asyncio.run(run_job(source_image, settings))
    except BrowserRunInterrupted as exc:
        assert str(exc) == "terminated_by_signal:SIGTERM"
    else:
        raise AssertionError("expected browser-backed failure")

    job_dir = next(path for path in settings.output_dir.iterdir() if path.is_dir())
    assert (job_dir / "failure_summary.json").exists()
    assert (job_dir / "browser_validation_summary.json").exists()
    log_text = (job_dir / "logs" / "job.jsonl").read_text(encoding="utf-8")
    assert "exception_caught" in log_text
    assert "failure_finalized" in log_text
    assert "terminal_status_update" in log_text
    connection = sqlite3.connect(settings.sqlite_path)
    try:
        row = connection.execute("select status, failed_at from jobs").fetchone()
    finally:
        connection.close()
    assert row is not None
    assert row[0] == "failed"
    assert row[1]


class FixtureEngine(BaseEngine):
    name = "fixture_engine"

    async def search_crop(self, crop, evidence, queries, settings, persistence, browser):
        del settings, persistence, browser
        title = evidence.visual_caption or evidence.category_hint or "fixture product"
        return [
            Candidate(
                engine=self.name,
                source="fixture",
                crop_id=crop.crop_id,
                query=queries[0].query if queries else "fixture-query",
                title=title,
                url=f"https://example.invalid/{crop.crop_id}",
                image_url=None,
                price="$12.34",
                brand=evidence.brand_guess,
                model=None,
                raw_confidence=0.75,
                signals={
                    "ocr_overlap": 0.0,
                    "model_overlap": 0.0,
                    "brand_match": 0.0,
                    "image_similarity": 0.0,
                    "cross_engine_support": 0.0,
                },
                raw={"fixture": True},
            )
        ]


def _make_settings(tmp_path: Path, **overrides) -> Settings:
    base = Settings(
        test_mode=True,
        no_network=True,
        enable_openrouter=False,
        output_dir=tmp_path / "data",
        sqlite_path=tmp_path / "data" / "jobs.db",
        langgraph_checkpoint_sqlite_path=tmp_path / "data" / "langgraph_checkpoints.db",
    )
    for key, value in overrides.items():
        setattr(base, key, value)
    base.output_dir.mkdir(parents=True, exist_ok=True)
    base.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    base.langgraph_checkpoint_sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    return base


def _make_source_image(path: Path) -> Path:
    image = Image.new("RGB", (240, 240), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((30, 30, 210, 210), outline="black", width=4)
    draw.rectangle((60, 60, 180, 180), fill="red")
    image.save(path)
    return path


def _build_stub_crops(source_image: Path):
    def _builder(*, image_path, settings, persistence):
        del image_path, settings
        crop_path = persistence.crops_dir / "crop_000.jpg"
        shutil.copyfile(source_image, crop_path)
        return [
            CropRecord(
                crop_id="crop_000",
                image_path=str(crop_path),
                box=(0, 0, 240, 240),
                width=240,
                height=240,
                quality_score=100.0,
                phash="ffffffffffffffff",
                source="fixture",
            )
        ]

    return _builder
