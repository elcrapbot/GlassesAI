from __future__ import annotations

from pathlib import Path
from typing import Any, TypedDict

from app.config import Settings
from app.models import CropEngineOutput, CropPayload


class SwarmGraphState(TypedDict, total=False):
    """Compact shared orchestration state.

    Runtime-only objects such as browser handles and DB connections are kept
    here while the graph is running, but state snapshots on disk intentionally
    strip those objects out.
    """

    state_version: int
    job_id: str
    source_image: str
    image_path: Path
    settings: Settings
    job_dir: Path
    current_node: str
    next_node: str
    crop_ids: list[str]
    crop_paths_by_id: dict[str, str]
    evidence_by_crop: dict[str, dict[str, object]]
    query_sets_by_crop: dict[str, list[dict[str, object]]]
    engine_plan_by_crop: dict[str, list[str]]
    engine_runs: list[dict[str, object]]
    dead_end_events: list[dict[str, object]]
    ui_map_artifacts: dict[str, list[str]]
    review_packets: list[str]
    review_actions: dict[str, dict[str, object]]
    candidates_by_crop: dict[str, list[dict[str, object]]]
    fused_candidates: list[dict[str, object]]
    final_result: dict[str, object]
    trace_log: list[dict[str, object]]
    transition_log: list[dict[str, object]]
    node_timings: list[dict[str, object]]
    budget_state: dict[str, object]
    retry_state: dict[str, int]
    last_persisted_at: str
    checkpoint_db_path: str
    resume_count: int
    crop_payloads: list[CropPayload]
    crop_outputs: list[CropEngineOutput]
    crops: list[dict[str, object]] | list[Any]
    engines: list[Any]
    browser: Any
    connection: Any
    persistence: Any
    logger: Any


def create_initial_state(*, image_path: Path, settings: Settings) -> SwarmGraphState:
    return {
        "image_path": image_path,
        "source_image": str(image_path),
        "settings": settings,
        "state_version": 1,
        "current_node": "detect_crops",
        "crop_ids": [],
        "crop_paths_by_id": {},
        "evidence_by_crop": {},
        "query_sets_by_crop": {},
        "engine_plan_by_crop": {},
        "engine_runs": [],
        "dead_end_events": [],
        "ui_map_artifacts": {},
        "review_packets": [],
        "review_actions": {},
        "candidates_by_crop": {},
        "fused_candidates": [],
        "trace_log": [],
        "transition_log": [],
        "node_timings": [],
        "budget_state": {},
        "retry_state": {},
        "resume_count": 0,
        "next_node": "detect_crops",
    }
