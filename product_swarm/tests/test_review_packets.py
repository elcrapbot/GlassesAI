from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path

import app.orchestrator_graph as og
from app.agent_contracts import ReviewPacketAction
from app.config import Settings
from app.graph_state import create_initial_state
from app.langgraph_runner import apply_review_and_resume
from app.main import build_job_runtime
from app.models import CropEvidence, CropRecord, SearchQuery
from app.review_packets import (
    apply_review_action,
    create_review_packet,
    load_review_packet,
    validate_review_packet,
    write_review_action,
)
from app.state_manager import load_state, persist_state
from PIL import Image, ImageDraw


def test_review_packet_ids_are_deterministic_and_non_overwriting(tmp_path: Path) -> None:
    packet_one = create_review_packet(
        job_dir=tmp_path,
        job_id="job-1",
        crop_id="crop_000",
        objective="Review blocked page.",
        ui_map_path=None,
        evidence_summary={},
        page_summary={"reason": "authorization_or_bot_gate"},
    )
    packet_two = create_review_packet(
        job_dir=tmp_path,
        job_id="job-1",
        crop_id="crop_000",
        objective="Review blocked page.",
        ui_map_path=None,
        evidence_summary={},
        page_summary={"reason": "authorization_or_bot_gate"},
    )
    assert packet_one.name == "crop-000-authorization-or-bot-gate-001.json"
    assert packet_two.name == "crop-000-authorization-or-bot-gate-002.json"


def test_review_packet_validation_rejects_malformed(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"packet_id": "x"}), encoding="utf-8")
    try:
        load_review_packet(path)
    except RuntimeError as exc:
        assert "review_packet_missing_field" in str(exc)
    else:
        raise AssertionError("expected malformed packet to fail validation")


def test_review_packet_validation_rejects_missing_artifact_paths(tmp_path: Path) -> None:
    packet_path = create_review_packet(
        job_dir=tmp_path,
        job_id="job-1",
        crop_id="crop_000",
        objective="Review blocked page.",
        ui_map_path=str(tmp_path / "missing-ui-map.json"),
        evidence_summary={},
        page_summary={"reason": "authorization_or_bot_gate"},
    )
    packet = load_review_packet(packet_path)
    try:
        validate_review_packet(packet, require_existing_artifacts=True)
    except RuntimeError as exc:
        assert "review_packet_missing_artifact" in str(exc)
    else:
        raise AssertionError("expected missing artifact path validation failure")


def test_review_packet_validation_rejects_inconsistent_applied_state(tmp_path: Path) -> None:
    packet_path = create_review_packet(
        job_dir=tmp_path,
        job_id="job-1",
        crop_id="crop_000",
        objective="Review blocked page.",
        ui_map_path=None,
        evidence_summary={},
        page_summary={"reason": "authorization_or_bot_gate"},
    )
    packet = load_review_packet(packet_path)
    packet["status"] = "applied"
    packet["review_action"] = None
    try:
        validate_review_packet(packet)
    except RuntimeError as exc:
        assert str(exc) == "review_packet_applied_missing_action"
    else:
        raise AssertionError("expected applied packet consistency failure")


def test_review_packet_duplicate_replay_is_rejected(tmp_path: Path) -> None:
    packet_path = create_review_packet(
        job_dir=tmp_path,
        job_id="job-1",
        crop_id="crop_000",
        objective="Review blocked page.",
        ui_map_path=None,
        evidence_summary={},
        page_summary={"reason": "authorization_or_bot_gate"},
    )
    action = ReviewPacketAction(
        job_id="job-1",
        crop_id="crop_000",
        packet_id=packet_path.stem,
        decision="skip",
        reason="manual_review_complete",
    )
    write_review_action(packet_path, action)
    apply_review_action(packet_path, action, resume_next_node="dead_end_recovery")
    try:
        apply_review_action(packet_path, action, resume_next_node="dead_end_recovery")
    except RuntimeError as exc:
        assert str(exc) == "review_packet_already_applied"
    else:
        raise AssertionError("expected duplicate replay rejection")


def test_dead_end_packet_replay_advances_job(tmp_path: Path, monkeypatch) -> None:
    source_image = _make_source_image(tmp_path / "dead_end.png")
    settings = _make_settings(tmp_path)
    runtime = build_job_runtime(image_path=source_image, settings=settings)
    crop, evidence, queries = _fixture_payload(source_image, tmp_path)
    state = create_initial_state(image_path=source_image, settings=settings)
    state.update(
        {
            "job_id": runtime["job_id"],
            "job_dir": runtime["job_dir"],
            "settings": settings,
            "connection": runtime["connection"],
            "persistence": runtime["persistence"],
            "logger": runtime["logger"],
            "crop_payloads": [(crop, evidence, queries)],
            "crops": [crop],
            "crop_ids": [crop.crop_id],
            "crop_paths_by_id": {crop.crop_id: crop.image_path},
            "evidence_by_crop": {crop.crop_id: evidence.as_dict()},
            "query_sets_by_crop": {crop.crop_id: [query.as_dict() for query in queries]},
            "crop_outputs": [(crop, evidence, queries, [])],
            "dead_end_events": [
                {
                    "crop_id": crop.crop_id,
                    "engine": "amazon_engine",
                    "url": "https://example.invalid/blocked",
                    "reason": "authorization_or_bot_gate",
                }
            ],
            "ui_map_artifacts": {crop.crop_id: []},
        }
    )
    persist_state(runtime["job_dir"], state)

    reviewed = asyncio.run(og._gatekeeper_review_node(state))
    packet_path = Path(reviewed["review_packets"][0])
    packet = load_review_packet(packet_path)
    assert packet["creation_reason"] == "authorization_or_bot_gate"
    assert packet["status"] == "pending"

    write_review_action(
        packet_path,
        ReviewPacketAction(
            job_id=runtime["job_id"],
            crop_id=crop.crop_id,
            packet_id=packet_path.stem,
            decision="backtrack",
            reason="manual_review_complete",
        ),
    )

    async def fake_resume(job_id: str, settings: Settings) -> dict[str, object]:
        resumed = load_state(settings.output_dir / job_id)
        assert resumed["next_node"] == "dead_end_recovery"
        return {"job_id": job_id, "status": "resumed"}

    monkeypatch.setattr("app.langgraph_runner.resume_langgraph_job", fake_resume)
    result = asyncio.run(apply_review_and_resume(packet_path, settings))
    replayed = load_review_packet(packet_path)
    assert result["status"] == "resumed"
    assert replayed["status"] == "applied"
    assert replayed["resume_next_node"] == "dead_end_recovery"
    assert replayed["replay_count"] == 1
    resumed = load_state(runtime["job_dir"])
    assert resumed["transition_log"][-1]["from"] == "review_packet_replay"
    assert resumed["transition_log"][-1]["to"] == "dead_end_recovery"
    log_text = (runtime["job_dir"] / "logs" / "job.jsonl").read_text(encoding="utf-8")
    assert "review_packet_created" in log_text
    assert "review_packet_applied" in log_text
    assert "authorization_or_bot_gate" in log_text
    assert "dead_end_recovery" in log_text
    runtime["connection"].close()


def _make_settings(tmp_path: Path) -> Settings:
    settings = Settings(
        test_mode=True,
        no_network=True,
        enable_openrouter=False,
        output_dir=tmp_path / "data",
        sqlite_path=tmp_path / "data" / "jobs.db",
        langgraph_checkpoint_sqlite_path=tmp_path / "data" / "langgraph_checkpoints.db",
    )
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
