from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.graph_state import SwarmGraphState
from app.utils.files import ensure_dir, write_json

STATE_FILENAME = "state_summary.json"
RESUME_STATE_FILENAME = "state_resume.json"
STATE_SCHEMA_VERSION = 2


def summarize_for_orchestrator(state: SwarmGraphState) -> str:
    summary = {
        "job_id": state.get("job_id"),
        "crop_count": len(state.get("crop_ids", [])),
        "blocked_pages": len(state.get("dead_end_events", [])),
        "review_packets": len(state.get("review_packets", [])),
        "candidate_crops": len(state.get("candidates_by_crop", {})),
        "trace_log_tail": state.get("trace_log", [])[-8:],
    }
    return json.dumps(summary, indent=2)


def summarize_for_navigation_review(packet: dict[str, object]) -> str:
    summary = {
        "objective": packet.get("objective"),
        "crop_id": packet.get("crop_id"),
        "evidence_summary": packet.get("evidence_summary"),
        "page_summary": packet.get("page_summary"),
        "ui_map_path": packet.get("ui_map_path"),
    }
    return json.dumps(summary, indent=2)


def persist_state(job_dir: Path, state: SwarmGraphState) -> Path:
    safe_state = _safe_state_snapshot(
        {
            **state,
            "state_version": int(state.get("state_version", STATE_SCHEMA_VERSION)),
            "last_persisted_at": datetime.now(UTC).isoformat(),
        }
    )
    summary_state = _compact_state_summary(safe_state)
    ensure_dir(job_dir)
    summary_path = job_dir / STATE_FILENAME
    resume_path = job_dir / RESUME_STATE_FILENAME
    write_json(summary_path, summary_state)
    write_json(resume_path, safe_state)
    return summary_path


def load_state(job_dir: Path) -> SwarmGraphState:
    resume_path = job_dir / RESUME_STATE_FILENAME
    summary_path = job_dir / STATE_FILENAME
    if resume_path.exists():
        return json.loads(resume_path.read_text(encoding="utf-8"))
    if summary_path.exists():
        return json.loads(summary_path.read_text(encoding="utf-8"))
    raise RuntimeError(f"missing_state_summary:{summary_path}")


def has_resume_state(job_dir: Path) -> bool:
    return (job_dir / RESUME_STATE_FILENAME).exists()


def normalize_loaded_state(state: SwarmGraphState) -> SwarmGraphState:
    normalized = dict(state)
    for key in ("image_path", "job_dir"):
        value = normalized.get(key)
        if isinstance(value, str):
            normalized[key] = Path(value)
    return normalized


def _safe_state_snapshot(state: SwarmGraphState) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in state.items():
        if key in {"connection", "persistence", "logger", "browser", "settings", "engines"}:
            continue
        result[key] = _convert_value(value)
    return result


def _compact_state_summary(state: dict[str, object]) -> dict[str, object]:
    crop_ids = [str(crop_id) for crop_id in state.get("crop_ids", []) if isinstance(crop_id, str)]
    candidates_by_crop = state.get("candidates_by_crop", {})
    candidate_counts = {}
    if isinstance(candidates_by_crop, dict):
        for crop_id, candidates in candidates_by_crop.items():
            if isinstance(crop_id, str) and isinstance(candidates, list):
                candidate_counts[crop_id] = len(candidates)
    return {
        "state_version": int(state.get("state_version", STATE_SCHEMA_VERSION)),
        "last_persisted_at": state.get("last_persisted_at"),
        "job_id": state.get("job_id"),
        "source_image": state.get("source_image"),
        "job_dir": state.get("job_dir"),
        "checkpoint_db_path": state.get("checkpoint_db_path"),
        "current_node": state.get("current_node"),
        "next_node": state.get("next_node"),
        "crop_ids": crop_ids,
        "crop_paths_by_id": state.get("crop_paths_by_id", {}),
        "candidate_counts_by_crop": candidate_counts,
        "dead_end_event_count": len(state.get("dead_end_events", [])),
        "review_packets": state.get("review_packets", []),
        "review_actions": state.get("review_actions", {}),
        "trace_log_tail": list(state.get("trace_log", []))[-12:],
        "transition_log": state.get("transition_log", []),
        "node_timings": state.get("node_timings", []),
        "budget_state": state.get("budget_state", {}),
        "retry_state": state.get("retry_state", {}),
        "resume_count": int(state.get("resume_count", 0)),
        "final_result": state.get("final_result"),
        "resume_state_file": RESUME_STATE_FILENAME,
    }


def _convert_list(values: list[Any] | tuple[Any, ...]) -> list[Any]:
    items: list[Any] = []
    for value in values:
        items.append(_convert_value(value))
    return items


def _convert_dict(payload: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in payload.items():
        result[key] = _convert_value(value)
    return result


def _convert_value(value: Any) -> Any:
    if hasattr(value, "as_dict"):
        return _convert_dict(value.as_dict())
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return _convert_dict(value)
    if isinstance(value, (list, tuple)):
        return _convert_list(value)
    return value
