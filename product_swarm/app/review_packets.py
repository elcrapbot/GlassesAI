from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from app.agent_contracts import ReviewPacketAction
from app.utils.files import ensure_dir, write_json

PACKET_SCHEMA_VERSION = 1
VALID_PACKET_STATUSES = {"pending", "applied"}
VALID_REVIEW_DECISIONS = {"backtrack", "skip", "parse", "click"}


def create_review_packet(
    *,
    job_dir: Path,
    job_id: str,
    crop_id: str,
    objective: str,
    ui_map_path: str | None,
    evidence_summary: dict[str, object],
    page_summary: dict[str, object],
) -> Path:
    creation_reason = str(page_summary.get("reason") or "review")
    packet_dir = ensure_dir(job_dir / "review_packets")
    packet_id = _allocate_packet_id(packet_dir=packet_dir, crop_id=crop_id, reason=creation_reason)
    artifact_paths = _normalize_artifact_paths([ui_map_path] if ui_map_path else [])
    packet = {
        "schema_version": PACKET_SCHEMA_VERSION,
        "packet_id": packet_id,
        "job_id": job_id,
        "crop_id": crop_id,
        "objective": objective,
        "creation_reason": creation_reason,
        "ui_map_path": ui_map_path,
        "artifact_paths": artifact_paths,
        "evidence_summary": evidence_summary,
        "page_summary": page_summary,
        "status": "pending",
        "created_at": datetime.now(UTC).isoformat(),
        "applied_at": None,
        "resume_next_node": None,
        "replay_count": 0,
        "review_action": None,
    }
    path = packet_dir / f"{packet_id}.json"
    write_json(path, packet)
    return path


def load_review_packet(path: Path) -> dict[str, object]:
    packet = json.loads(path.read_text(encoding="utf-8"))
    return validate_review_packet(packet)


def write_review_action(path: Path, action: ReviewPacketAction) -> dict[str, object]:
    packet = load_review_packet(path)
    _validate_action_matches_packet(packet, action)
    packet["review_action"] = action.as_dict()
    write_json(path, packet)
    return packet


def apply_review_action(path: Path, action: ReviewPacketAction, *, resume_next_node: str | None = None) -> dict[str, object]:
    packet = load_review_packet(path)
    _validate_action_matches_packet(packet, action)
    existing_action = packet.get("review_action")
    if existing_action is not None and existing_action != action.as_dict():
        raise RuntimeError("review_packet_existing_action_mismatch")
    packet["review_action"] = action.as_dict()
    packet["status"] = "applied"
    packet["applied_at"] = datetime.now(UTC).isoformat()
    packet["resume_next_node"] = resume_next_node
    packet["replay_count"] = int(packet.get("replay_count", 0)) + 1
    write_json(path, packet)
    return packet


def validate_review_packet(packet: dict[str, object], *, require_existing_artifacts: bool = False) -> dict[str, object]:
    required_fields = (
        "schema_version",
        "packet_id",
        "job_id",
        "crop_id",
        "objective",
        "creation_reason",
        "evidence_summary",
        "page_summary",
        "status",
        "replay_count",
    )
    for field in required_fields:
        if field not in packet:
            raise RuntimeError(f"review_packet_missing_field:{field}")
    if packet["schema_version"] != PACKET_SCHEMA_VERSION:
        raise RuntimeError("review_packet_schema_version_mismatch")
    if not isinstance(packet["packet_id"], str) or not packet["packet_id"]:
        raise RuntimeError("review_packet_invalid_packet_id")
    if not isinstance(packet["job_id"], str) or not packet["job_id"]:
        raise RuntimeError("review_packet_invalid_job_id")
    if not isinstance(packet["crop_id"], str) or not packet["crop_id"]:
        raise RuntimeError("review_packet_invalid_crop_id")
    if not isinstance(packet["objective"], str) or not packet["objective"]:
        raise RuntimeError("review_packet_invalid_objective")
    ui_map_path = packet.get("ui_map_path")
    if ui_map_path is not None and not isinstance(ui_map_path, str):
        raise RuntimeError("review_packet_invalid_ui_map_path")
    if not isinstance(packet["evidence_summary"], dict):
        raise RuntimeError("review_packet_invalid_evidence_summary")
    if not isinstance(packet["page_summary"], dict):
        raise RuntimeError("review_packet_invalid_page_summary")
    if packet["status"] not in VALID_PACKET_STATUSES:
        raise RuntimeError("review_packet_invalid_status")
    artifact_paths = _normalize_artifact_paths(packet.get("artifact_paths", []))
    packet["artifact_paths"] = artifact_paths
    if not isinstance(artifact_paths, list):
        raise RuntimeError("review_packet_invalid_artifact_paths")
    if require_existing_artifacts:
        for artifact in artifact_paths:
            if artifact and not Path(str(artifact)).exists():
                raise RuntimeError(f"review_packet_missing_artifact:{artifact}")
    replay_count = packet.get("replay_count")
    if not isinstance(replay_count, int) or replay_count < 0:
        raise RuntimeError("review_packet_invalid_replay_count")
    for field in ("created_at", "applied_at", "resume_next_node"):
        if field in packet and packet[field] is not None and not isinstance(packet[field], str):
            raise RuntimeError(f"review_packet_invalid_{field}")
    review_action = packet.get("review_action")
    if review_action is not None:
        if not isinstance(review_action, dict):
            raise RuntimeError("review_packet_invalid_review_action")
        for field in ("job_id", "crop_id", "packet_id", "decision", "reason"):
            if field not in review_action:
                raise RuntimeError(f"review_packet_invalid_review_action:{field}")
        if review_action.get("decision") not in VALID_REVIEW_DECISIONS:
            raise RuntimeError("review_packet_invalid_review_action:decision")
        target_element_index = review_action.get("target_element_index")
        if target_element_index is not None and not isinstance(target_element_index, int):
            raise RuntimeError("review_packet_invalid_review_action:target_element_index")
    _validate_status_consistency(packet)
    return packet


def _allocate_packet_id(*, packet_dir: Path, crop_id: str, reason: str) -> str:
    safe_crop = _slug(crop_id)
    safe_reason = _slug(reason)
    prefix = f"{safe_crop}-{safe_reason}"
    index = 1
    while True:
        packet_id = f"{prefix}-{index:03d}"
        if not (packet_dir / f"{packet_id}.json").exists():
            return packet_id
        index += 1


def _slug(value: str) -> str:
    cleaned = "".join(ch.lower() if ch.isalnum() else "-" for ch in value.strip())
    collapsed = "-".join(part for part in cleaned.split("-") if part)
    return collapsed or "packet"


def _normalize_artifact_paths(paths: object) -> list[str]:
    if not isinstance(paths, list):
        raise RuntimeError("review_packet_invalid_artifact_paths")
    normalized: list[str] = []
    seen: set[str] = set()
    for item in paths:
        value = str(item).strip()
        if not value or value in seen:
            continue
        normalized.append(value)
        seen.add(value)
    return normalized


def _validate_action_matches_packet(packet: dict[str, object], action: ReviewPacketAction) -> None:
    if packet.get("status") == "applied":
        raise RuntimeError("review_packet_already_applied")
    if action.job_id != packet["job_id"] or action.crop_id != packet["crop_id"] or action.packet_id != packet["packet_id"]:
        raise RuntimeError("review_packet_action_mismatch")
    if action.decision not in VALID_REVIEW_DECISIONS:
        raise RuntimeError("review_packet_invalid_decision")


def _validate_status_consistency(packet: dict[str, object]) -> None:
    status = packet["status"]
    review_action = packet.get("review_action")
    applied_at = packet.get("applied_at")
    resume_next_node = packet.get("resume_next_node")
    if status == "pending":
        if applied_at is not None:
            raise RuntimeError("review_packet_pending_has_applied_at")
        if resume_next_node is not None:
            raise RuntimeError("review_packet_pending_has_resume_next_node")
    if status == "applied":
        if review_action is None:
            raise RuntimeError("review_packet_applied_missing_action")
        if applied_at is None:
            raise RuntimeError("review_packet_applied_missing_applied_at")
