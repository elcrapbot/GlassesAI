from __future__ import annotations

import asyncio
import json
import shutil
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import app.orchestrator_graph as og
from app.agent_contracts import ReviewPacketAction
from app.config import Settings
from app.graph_state import create_initial_state
from app.langgraph_checkpoint import SQLiteLangGraphSaver
from app.langgraph_runner import (
    _execute_graph,
    _graph_config,
    _rehydrate_crop_outputs,
    _rehydrate_crop_payloads,
    resume_langgraph_job,
)
from app.main import build_job_runtime, resume_job_runtime
from app.models import Candidate, CropEvidence, CropRecord, SearchQuery
from app.review_packets import create_review_packet, write_review_action
from app.state_manager import load_state, normalize_loaded_state, persist_state
from langgraph.graph import END, START, StateGraph
from PIL import Image, ImageDraw


def test_langgraph_compiles(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    graph = og.compile_swarm_graph(settings)
    assert graph is not None


def test_checkpoint_written_and_resume_from_interrupt(tmp_path: Path, monkeypatch) -> None:
    settings = _make_settings(tmp_path, langgraph_interrupt_on_review=False)
    saver = SQLiteLangGraphSaver(settings.langgraph_checkpoint_sqlite_path, output_dir=settings.output_dir)
    graph = _build_tiny_checkpoint_graph(saver)

    async def run_flow():
        config = _graph_config("tiny-thread")
        partial = await graph.ainvoke({"count": 1}, config=config, interrupt_before=["finish"])
        resumed = await graph.ainvoke(None, config=config)
        return partial, resumed

    partial, resumed = asyncio.run(run_flow())

    assert partial["count"] == 2
    assert resumed["count"] == 12
    assert saver.has_checkpoint("tiny-thread")
    with sqlite3.connect(settings.langgraph_checkpoint_sqlite_path) as connection:
        checkpoint_count = connection.execute("select count(*) from langgraph_checkpoints where thread_id = ?", ("tiny-thread",)).fetchone()
    assert checkpoint_count is not None
    assert checkpoint_count[0] >= 1


def test_graph_starts_and_persists_detect_state(tmp_path: Path, monkeypatch) -> None:
    source_image = _make_source_image(tmp_path / "start_source.png")
    settings = _make_settings(tmp_path)
    crop, evidence, queries = _fixture_payload(source_image, tmp_path)

    async def fake_build_crop_payloads(*, image_path, settings, job_id, persistence, logger):
        del image_path, settings, job_id, persistence, logger
        return [(crop, evidence, queries)], [], None

    monkeypatch.setattr("app.orchestrator_graph.build_crop_payloads", fake_build_crop_payloads)

    state = asyncio.run(og._detect_crops_node(create_initial_state(image_path=source_image, settings=settings)))

    job_dir = settings.output_dir / str(state["job_id"])
    persisted = load_state(job_dir)
    assert state["next_node"] == "extract_evidence"
    assert (job_dir / "state_summary.json").exists()
    assert (job_dir / "state_resume.json").exists()
    assert persisted["transition_log"][0]["from"] == "detect_crops"
    assert persisted["transition_log"][0]["to"] == "extract_evidence"
    assert "completed_at" in persisted["node_timings"][0]


def test_orchestration_nodes_reach_emit_result(tmp_path: Path, monkeypatch) -> None:
    source_image = _make_source_image(tmp_path / "graph_source.png")
    settings = _make_settings(tmp_path, langgraph_interrupt_on_review=False)
    crop, evidence, queries = _fixture_payload(source_image, tmp_path)
    candidate = _fixture_candidate(crop_id=crop.crop_id, query=queries[0].query)

    async def fake_build_crop_payloads(*, image_path, settings, job_id, persistence, logger):
        del image_path, settings, job_id, persistence, logger
        return [(crop, evidence, queries)], [], None

    async def fake_run_crop_engines_batch(*, job_id, crop_payloads, engines, settings, persistence, logger, browser):
        del job_id, engines, settings, persistence, logger, browser
        return [(crop_payloads[0][0], crop_payloads[0][1], crop_payloads[0][2], [candidate])]

    monkeypatch.setattr("app.orchestrator_graph.build_crop_payloads", fake_build_crop_payloads)
    monkeypatch.setattr("app.orchestrator_graph.run_crop_engines_batch", fake_run_crop_engines_batch)

    async def run_flow():
        state = create_initial_state(image_path=source_image, settings=settings)
        state = await og._detect_crops_node(state)
        state = await og._extract_evidence_node(state)
        state = await og._build_queries_node(state)
        state = await og._plan_engines_node(state)
        state = await og._run_engines_node(state)
        state = await og._fuse_candidates_node(state)
        state = await og._emit_result_node(state)
        return state

    state = asyncio.run(run_flow())

    job_dir = settings.output_dir / str(state["job_id"])
    persisted = load_state(job_dir)
    assert (job_dir / "final_result.json").exists()
    assert state["next_node"] == "emit_result"
    assert persisted["transition_log"][0]["from"] == "detect_crops"
    assert persisted["transition_log"][-1]["from"] == "emit_result"
    assert any(item["node"] == "emit_result" for item in persisted["node_timings"])
    log_text = (job_dir / "logs" / "job.jsonl").read_text(encoding="utf-8")
    assert "graph_transition" in log_text
    assert "graph_state_persisted" in log_text


def test_review_packet_resume_state_is_coherent(tmp_path: Path) -> None:
    source_image = _make_source_image(tmp_path / "resume_source.png")
    settings = _make_settings(tmp_path, langgraph_interrupt_on_review=False)
    runtime = build_job_runtime(image_path=source_image, settings=settings)
    crop, evidence, queries = _fixture_payload(source_image, tmp_path)
    packet_path = create_review_packet(
        job_dir=runtime["job_dir"],
        job_id=runtime["job_id"],
        crop_id=crop.crop_id,
        objective="Review unresolved crop and continue.",
        ui_map_path=None,
        evidence_summary=evidence.as_dict(),
        page_summary={"reason": "no_candidates"},
    )
    write_review_action(
        packet_path,
        ReviewPacketAction(
            job_id=runtime["job_id"],
            crop_id=crop.crop_id,
            packet_id=packet_path.stem,
            decision="skip",
            reason="manual_review_complete",
        ),
    )
    state = create_initial_state(image_path=source_image, settings=settings)
    state.update(
        {
            "job_id": runtime["job_id"],
            "job_dir": runtime["job_dir"],
            "crop_payloads": [(crop, evidence, queries)],
            "crops": [crop],
            "crop_ids": [crop.crop_id],
            "crop_paths_by_id": {crop.crop_id: crop.image_path},
            "evidence_by_crop": {crop.crop_id: evidence.as_dict()},
            "query_sets_by_crop": {crop.crop_id: [query.as_dict() for query in queries]},
            "crop_outputs": [(crop, evidence, queries, [])],
            "review_packets": [str(packet_path)],
            "candidates_by_crop": {crop.crop_id: []},
            "all_candidates": [],
            "crop_results": [],
            "top_products": [],
            "fused_candidates": [],
            "next_node": "fuse_candidates",
        }
    )
    persist_state(runtime["job_dir"], state)
    runtime["connection"].close()

    async def run_resume_flow():
        packet = write_review_action(
            packet_path,
            ReviewPacketAction(
                job_id=runtime["job_id"],
                crop_id=crop.crop_id,
                packet_id=packet_path.stem,
                decision="skip",
                reason="manual_review_complete",
            ),
        )
        loaded = normalize_loaded_state(load_state(runtime["job_dir"]))
        loaded["review_actions"] = {crop.crop_id: packet["review_action"]}
        loaded["resume_count"] = int(loaded.get("resume_count", 0)) + 1
        loaded["next_node"] = "fuse_candidates"
        loaded["crop_payloads"] = _rehydrate_crop_payloads(loaded)
        loaded["crop_outputs"] = _rehydrate_crop_outputs(loaded["crop_outputs"])
        loaded["crops"] = [crop for crop, _evidence, _queries in loaded["crop_payloads"]]
        normalized = og._complete_node(
            state=loaded,
            node_name="review_resume",
            next_node="fuse_candidates",
            started=0.0,
            detail={"packet_id": packet_path.stem},
        )
        persist_state(runtime["job_dir"], normalized)
        runtime2 = resume_job_runtime(
            job_id=runtime["job_id"],
            source_image=str(source_image),
            settings=settings,
            job_dir=runtime["job_dir"],
        )
        normalized.update(
                {
                    "settings": settings,
                    "engines": [],
                    "connection": runtime2["connection"],
                    "persistence": runtime2["persistence"],
                    "logger": runtime2["logger"],
                }
        )
        normalized = await og._fuse_candidates_node(normalized)
        normalized = await og._emit_result_node(normalized)
        return normalized

    state = asyncio.run(run_resume_flow())

    resumed = load_state(runtime["job_dir"])
    assert state["next_node"] == "emit_result"
    assert resumed["resume_count"] >= 1
    assert resumed["review_actions"][crop.crop_id]["decision"] == "skip"
    assert (runtime["job_dir"] / "final_result.json").exists()


def test_resume_langgraph_job_rejects_missing_resume_state(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    job_dir = settings.output_dir / "missing-job"
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "state_summary.json").write_text("{}", encoding="utf-8")

    try:
        asyncio.run(resume_langgraph_job("missing-job", settings))
    except RuntimeError as exc:
        assert "missing_resume_state" in str(exc)
    else:
        raise AssertionError("expected missing resume snapshot to fail clearly")


def test_resume_langgraph_job_uses_checkpoint_when_available(tmp_path: Path, monkeypatch) -> None:
    source_image = _make_source_image(tmp_path / "resume_checkpoint_source.png")
    settings = _make_settings(tmp_path)
    runtime = build_job_runtime(image_path=source_image, settings=settings)
    persist_state(
        runtime["job_dir"],
        {
            "job_id": runtime["job_id"],
            "job_dir": runtime["job_dir"],
            "source_image": str(source_image),
            "image_path": source_image,
            "next_node": "emit_result",
            "settings": settings,
        },
    )
    (runtime["job_dir"] / "state_resume.json").write_text('{"broken": true}', encoding="utf-8")
    (runtime["job_dir"] / "state_summary.json").write_text('{"broken": true}', encoding="utf-8")
    runtime["connection"].close()

    checkpoint_values = {
        "job_id": runtime["job_id"],
        "job_dir": runtime["job_dir"],
        "source_image": str(source_image),
        "image_path": str(source_image),
        "next_node": "emit_result",
    }

    @dataclass
    class Snapshot:
        values: dict[str, object]
        next: tuple[str, ...]
        config: dict[str, object]

    class FakeGraph:
        async def aget_state(self, config):
            return Snapshot(
                values=checkpoint_values,
                next=("emit_result",),
                config={"configurable": {"checkpoint_id": "cp-123"}},
            )

    async def fake_execute_graph(*, graph, state, config, input_value):
        del graph, state, config
        assert input_value is None
        return {"job_id": runtime["job_id"], "num_candidates": 1}

    monkeypatch.setattr("app.langgraph_runner._build_checkpoint_saver", lambda _settings: _FakeSaver(True))
    monkeypatch.setattr("app.langgraph_runner.compile_swarm_graph", lambda settings, checkpointer=None: FakeGraph())
    monkeypatch.setattr("app.langgraph_runner._execute_graph", fake_execute_graph)

    result = asyncio.run(resume_langgraph_job(runtime["job_id"], settings))

    assert result["num_candidates"] == 1
    log_text = (runtime["job_dir"] / "logs" / "job.jsonl").read_text(encoding="utf-8")
    assert "graph_checkpoint_loaded" in log_text
    assert '"resume_source": "checkpoint"' in log_text


def test_resume_langgraph_job_falls_back_to_summary_without_checkpoint(tmp_path: Path, monkeypatch) -> None:
    source_image = _make_source_image(tmp_path / "resume_summary_source.png")
    settings = _make_settings(tmp_path)
    runtime = build_job_runtime(image_path=source_image, settings=settings)
    state = create_initial_state(image_path=source_image, settings=settings)
    state.update(
        {
            "job_id": runtime["job_id"],
            "job_dir": runtime["job_dir"],
            "source_image": str(source_image),
            "image_path": source_image,
            "next_node": "emit_result",
        }
    )
    persist_state(runtime["job_dir"], state)
    runtime["connection"].close()

    async def fake_execute_graph(*, graph, state, config, input_value):
        del graph, config
        assert isinstance(input_value, dict)
        assert state["next_node"] == "emit_result"
        return {"job_id": runtime["job_id"], "num_candidates": 0}

    monkeypatch.setattr("app.langgraph_runner._build_checkpoint_saver", lambda _settings: _FakeSaver(False))
    monkeypatch.setattr("app.langgraph_runner.compile_swarm_graph", lambda settings, checkpointer=None: object())
    monkeypatch.setattr("app.langgraph_runner._execute_graph", fake_execute_graph)

    result = asyncio.run(resume_langgraph_job(runtime["job_id"], settings))

    assert result["num_candidates"] == 0
    log_text = (runtime["job_dir"] / "logs" / "job.jsonl").read_text(encoding="utf-8")
    assert "graph_checkpoint_missing_fallback" in log_text
    assert '"resume_source": "state_summary"' in log_text


def test_langgraph_failure_marks_job_failed_and_writes_summary(tmp_path: Path) -> None:
    source_image = _make_source_image(tmp_path / "failed_graph_source.png")
    settings = _make_settings(tmp_path)
    runtime = build_job_runtime(image_path=source_image, settings=settings)
    state = create_initial_state(image_path=source_image, settings=settings)
    state.update(runtime)
    state["current_node"] = "detect_crops"
    state["next_node"] = "detect_crops"

    class FailingGraph:
        async def ainvoke(self, state, config=None):
            del state, config
            raise RuntimeError("boom_graph")

    try:
        asyncio.run(_execute_graph(graph=FailingGraph(), state=state, config=_graph_config(runtime["job_id"]), input_value=state))
    except RuntimeError as exc:
        assert str(exc) == "boom_graph"
    else:
        raise AssertionError("expected langgraph failure")

    job_dir = runtime["job_dir"]
    failure_payload = json.loads((job_dir / "failure_summary.json").read_text(encoding="utf-8"))
    assert failure_payload["mode"] == "langgraph"
    assert failure_payload["stage"] == "detect_crops"
    assert failure_payload["error_type"] == "RuntimeError"
    assert failure_payload["error_message"] == "boom_graph"
    assert failure_payload["traceback_path"].endswith("artifacts/runtime/failures/traceback.txt")
    assert Path(failure_payload["traceback_path"]).exists()
    assert failure_payload["last_known_state_summary_path"]
    assert Path(failure_payload["last_known_state_summary_path"]).exists()
    log_text = (job_dir / "logs" / "job.jsonl").read_text(encoding="utf-8")
    assert "failure_finalized" in log_text
    assert "terminal_status_update" in log_text

    connection = sqlite3.connect(settings.sqlite_path)
    try:
        row = connection.execute("select status, failed_at from jobs where job_id = ?", (runtime["job_id"],)).fetchone()
    finally:
        connection.close()
    assert row is not None
    assert row[0] == "failed"
    assert row[1]


def test_failure_finalization_is_idempotent(tmp_path: Path) -> None:
    source_image = _make_source_image(tmp_path / "idempotent_source.png")
    settings = _make_settings(tmp_path)
    runtime = build_job_runtime(image_path=source_image, settings=settings)
    summary_path = runtime["job_dir"] / "state_summary.json"
    summary_path.write_text("{}", encoding="utf-8")
    error = RuntimeError("repeat_failure")

    first = runtime["persistence"].finalize_job_failure(
        job_id=runtime["job_id"],
        source_image=str(source_image),
        mode="langgraph",
        stage="detect_crops",
        error=error,
        traceback_text="traceback-one",
        last_state_summary_path=summary_path,
    )
    second = runtime["persistence"].finalize_job_failure(
        job_id=runtime["job_id"],
        source_image=str(source_image),
        mode="langgraph",
        stage="detect_crops",
        error=error,
        traceback_text="traceback-two",
        last_state_summary_path=summary_path,
    )
    runtime["connection"].close()

    failure_payload = json.loads((runtime["job_dir"] / "failure_summary.json").read_text(encoding="utf-8"))
    assert first["failed_at"] == second["failed_at"] == failure_payload["failed_at"]
    traceback_path = Path(failure_payload["traceback_path"])
    assert traceback_path.read_text(encoding="utf-8") == "traceback-two"

    connection = sqlite3.connect(settings.sqlite_path)
    try:
        status_row = connection.execute("select status, failed_at from jobs where job_id = ?", (runtime["job_id"],)).fetchone()
        artifact_count = connection.execute(
            "select count(*) from artifacts where job_id = ? and kind in ('failure_summary_json', 'failure_traceback_txt')",
            (runtime["job_id"],),
        ).fetchone()
    finally:
        connection.close()
    assert status_row is not None
    assert status_row[0] == "failed"
    assert status_row[1] == failure_payload["failed_at"]
    assert artifact_count is not None
    assert artifact_count[0] == 2


def _make_settings(tmp_path: Path, **overrides) -> Settings:
    settings = Settings(
        test_mode=True,
        no_network=True,
        enable_openrouter=False,
        output_dir=tmp_path / "data",
        sqlite_path=tmp_path / "data" / "jobs.db",
        langgraph_checkpoint_sqlite_path=tmp_path / "data" / "langgraph_checkpoints.db",
    )
    for key, value in overrides.items():
        setattr(settings, key, value)
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    settings.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    settings.langgraph_checkpoint_sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    return settings


def _make_source_image(path: Path) -> Path:
    image = Image.new("RGB", (200, 200), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((20, 20, 180, 180), fill="red", outline="black", width=3)
    image.save(path)
    return path


def _fixture_payload(source_image: Path, tmp_path: Path) -> tuple[CropRecord, CropEvidence, list[SearchQuery]]:
    crop_path = tmp_path / f"{source_image.stem}_crop.jpg"
    shutil.copyfile(source_image, crop_path)
    crop = CropRecord(
        crop_id="crop_000",
        image_path=str(crop_path),
        box=(0, 0, 200, 200),
        width=200,
        height=200,
        quality_score=99.0,
        phash="ffffffffffffffff",
        source="fixture",
    )
    evidence = CropEvidence(
        crop_id="crop_000",
        ocr_text="fixture kettle",
        ocr_confidence=0.9,
        model_fragments=[],
        brand_guess="Fixture",
        visual_caption="Fixture red product package",
        colors=["red"],
        category_hint="product package",
        phash="ffffffffffffffff",
        notes=[],
    )
    queries = [SearchQuery(crop_id="crop_000", query="fixture kettle", query_type="ocr_exact", priority=1)]
    return crop, evidence, queries


def _fixture_candidate(*, crop_id: str, query: str) -> Candidate:
    return Candidate(
        engine="stub_engine",
        source="stub",
        crop_id=crop_id,
        query=query,
        title="Fixture kettle",
        url="https://example.invalid/fixture-kettle",
        image_url=None,
        price="$9.99",
        brand="Fixture",
        model=None,
        raw_confidence=0.8,
        signals={
            "ocr_overlap": 0.0,
            "model_overlap": 0.0,
            "brand_match": 0.0,
            "image_similarity": 0.0,
            "cross_engine_support": 0.0,
        },
        raw={},
    )


def _build_tiny_checkpoint_graph(saver: SQLiteLangGraphSaver):
    async def add_one(state):
        return {"count": state.get("count", 0) + 1}

    async def finish(state):
        return {"count": state.get("count", 0) + 10}

    builder = StateGraph(dict)
    builder.add_node("add_one", add_one)
    builder.add_node("finish", finish)
    builder.add_edge(START, "add_one")
    builder.add_edge("add_one", "finish")
    builder.add_edge("finish", END)
    return builder.compile(checkpointer=saver)


class _FakeSaver:
    def __init__(self, has_checkpoint: bool) -> None:
        self._has_checkpoint = has_checkpoint

    def has_checkpoint(self, thread_id: str) -> bool:
        del thread_id
        return self._has_checkpoint
