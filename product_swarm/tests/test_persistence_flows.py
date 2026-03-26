from __future__ import annotations

import json
from pathlib import Path

from app.config import Settings
from app.db import connect_db
from app.graph_state import create_initial_state
from app.models import Candidate, CropEvidence, CropRecord
from app.persistence import Persistence
from app.state_manager import load_state, persist_state


def test_save_job_updates_in_place(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    connection = connect_db(settings.sqlite_path)
    persistence = Persistence(connection, settings.output_dir / "job-one")

    persistence.save_job(job_id="job-one", source_image="/tmp/source.png", status="running")
    persistence.save_job(job_id="job-one", source_image="/tmp/source.png", status="completed")

    rows = connection.execute("select job_id, status, schema_version, created_at, updated_at, failed_at from jobs").fetchall()
    assert len(rows) == 1
    assert rows[0]["job_id"] == "job-one"
    assert rows[0]["status"] == "completed"
    assert rows[0]["schema_version"] == 4
    assert rows[0]["created_at"] is not None
    assert rows[0]["updated_at"] is not None
    assert rows[0]["failed_at"] is None


def test_crop_records_are_unique_per_job(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    connection = connect_db(settings.sqlite_path)
    first = Persistence(connection, settings.output_dir / "job-a")
    second = Persistence(connection, settings.output_dir / "job-b")

    first.save_crop(job_id="job-a", crop=_fixture_crop(first.crops_dir / "crop_000.jpg"))
    second.save_crop(job_id="job-b", crop=_fixture_crop(second.crops_dir / "crop_000.jpg"))

    rows = connection.execute(
        "select job_id, crop_id, image_path from crop_records where crop_id = ? order by job_id",
        ("crop_000",),
    ).fetchall()
    assert len(rows) == 2
    assert rows[0]["job_id"] == "job-a"
    assert rows[1]["job_id"] == "job-b"


def test_candidate_storage_keeps_normalized_columns(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    connection = connect_db(settings.sqlite_path)
    persistence = Persistence(connection, settings.output_dir / "job-candidate")
    candidate = Candidate(
        engine="fixture_engine",
        source="fixture",
        crop_id="crop_000",
        query="fixture kettle",
        title="Fixture kettle",
        url="https://example.invalid/fixture-kettle",
        image_url="https://example.invalid/fixture.png",
        price="$9.99",
        brand="Fixture",
        model="FX-1000",
        raw_confidence=0.8,
        normalized_score=1.1,
        signals={
            "ocr_overlap": 0.0,
            "model_overlap": 0.0,
            "brand_match": 0.0,
            "image_similarity": 0.0,
            "cross_engine_support": 0.0,
        },
        raw={"fixture": True},
    )

    persistence.save_candidate(job_id="job-candidate", candidate=candidate)

    row = connection.execute(
        """
        select engine, source, query, title, url, image_url, price, brand, model, raw_confidence, normalized_score, payload
        from candidates
        where job_id = ?
        """,
        ("job-candidate",),
    ).fetchone()
    assert row is not None
    assert row["engine"] == "fixture_engine"
    assert row["source"] == "fixture"
    assert row["query"] == "fixture kettle"
    assert row["brand"] == "Fixture"
    assert row["model"] == "FX-1000"
    assert row["normalized_score"] == 1.1
    payload = json.loads(row["payload"])
    assert payload["url"] == "https://example.invalid/fixture-kettle"


def test_artifact_paths_are_stored_consistently(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    connection = connect_db(settings.sqlite_path)
    persistence = Persistence(connection, settings.output_dir / "job-artifact")
    artifact_path = persistence.artifacts_dir / "crop_000" / "amazon_engine" / "failure.html"
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_path.write_text("<html></html>", encoding="utf-8")

    persistence.save_artifact(
        job_id="job-artifact",
        crop_id="crop_000",
        engine="amazon_engine",
        kind="failure_html",
        path=artifact_path,
        payload={"reason": "timeout"},
    )

    row = connection.execute(
        "select path, relative_path from artifacts where job_id = ? and kind = ?",
        ("job-artifact", "failure_html"),
    ).fetchone()
    assert row is not None
    assert row["path"] == str(artifact_path.resolve())
    assert row["relative_path"] == "artifacts/crop_000/amazon_engine/failure.html"


def test_save_evidence_writes_file_and_db_artifact(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    connection = connect_db(settings.sqlite_path)
    persistence = Persistence(connection, settings.output_dir / "job-evidence")
    evidence = CropEvidence(
        crop_id="crop_000",
        ocr_text="fixture kettle",
        ocr_confidence=0.9,
        model_fragments=["FX-1000"],
        brand_guess="Fixture",
        visual_caption="fixture red package",
        colors=["red"],
        category_hint="product package",
        phash="abc",
        notes=[],
    )

    persistence.save_evidence(evidence)

    assert (persistence.evidence_dir / "crop_000.json").exists()
    row = connection.execute(
        "select engine, kind, relative_path from artifacts where kind = 'evidence_json'"
    ).fetchone()
    assert row is not None
    assert row["engine"] == "evidence"
    assert row["relative_path"] == "evidence/crop_000.json"


def test_persist_state_writes_compact_summary_and_resume_snapshot(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    state = create_initial_state(image_path=tmp_path / "source.png", settings=settings)
    state.update(
        {
            "job_id": "job-state",
            "job_dir": settings.output_dir / "job-state",
            "crop_ids": ["crop_000"],
            "crop_paths_by_id": {"crop_000": "/tmp/crop_000.jpg"},
            "candidates_by_crop": {"crop_000": [{"title": "Fixture kettle"}]},
            "crop_payloads": [("large", "runtime", "payload")],
            "crop_outputs": [("large", "runtime", "output", "payload")],
            "trace_log": [{"node": "detect_crops"}],
        }
    )

    persist_state(settings.output_dir / "job-state", state)

    summary = json.loads((settings.output_dir / "job-state" / "state_summary.json").read_text(encoding="utf-8"))
    loaded = load_state(settings.output_dir / "job-state")
    assert "crop_payloads" not in summary
    assert "crop_outputs" not in summary
    assert summary["candidate_counts_by_crop"]["crop_000"] == 1
    assert summary["resume_state_file"] == "state_resume.json"
    assert loaded["crop_payloads"] == [["large", "runtime", "payload"]]
    assert loaded["crop_outputs"] == [["large", "runtime", "output", "payload"]]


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


def _fixture_crop(path: Path) -> CropRecord:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"fixture")
    return CropRecord(
        crop_id="crop_000",
        image_path=str(path),
        box=(0, 0, 10, 10),
        width=10,
        height=10,
        quality_score=1.0,
        phash="fff",
        source="fixture",
    )
