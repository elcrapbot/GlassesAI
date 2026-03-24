#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


BUY_ACTIONS = {"buy", "hit"}
POSSIBLE_ACTIONS = {"possible"}
SKIP_ACTIONS = {"skip"}
GENERIC_SKIP_EVIDENCE = {"", "skip", "skip.", "unknown", "none", "n/a"}
SPECIFIC_RETRIEVAL_REASONS = {
    "reference_corpus_missing",
    "visual_backend_unavailable",
    "visual_index_unavailable",
    "reference_index_not_built",
    "low_crop_quality",
    "ocr_engine_unavailable",
    "barcode_not_found",
    "no_catalog_match",
    "retrieval_disabled_by_route",
    "glare_obscures_label",
}


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: validate_multi_item_crop_semantics.py <scan_artifact>")
        return 2

    artifact_path = Path(sys.argv[1])
    if not artifact_path.is_file():
        return _print_and_exit(
            build_fail(
                stage_reached="artifact_missing",
                missing_signals=["scan_artifact"],
                blocker="scan artifact missing",
                recommended_next_action="rerun the multi-item crop proposal scan to regenerate the proof artifact",
                progress_state="semantic_stage_a_failed",
                summary="Artifact missing.",
                crop_count=0,
                useful_identifier_count=0,
                candidate_match_count=0,
                retrieval_reason_count=0,
                evidence_backed_decision_count=0,
            ),
            artifact_path=artifact_path,
        )

    try:
        payload = load_json_payload(artifact_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return _print_and_exit(
            build_fail(
                stage_reached="structural_invalid",
                missing_signals=["parseable_json"],
                blocker=f"failed to parse scan artifact: {exc}",
                recommended_next_action="rerun the scan and inspect why the proof artifact is not valid JSON",
                progress_state="validation_failed",
                summary="Artifact is not parseable JSON.",
                crop_count=0,
                useful_identifier_count=0,
                candidate_match_count=0,
                retrieval_reason_count=0,
                evidence_backed_decision_count=0,
            ),
            artifact_path=artifact_path,
        )

    return _print_and_exit(evaluate_payload(payload), artifact_path=artifact_path)


def load_json_payload(raw_text: str) -> dict[str, Any]:
    start = raw_text.find("{")
    end = raw_text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("no JSON object found")
    return json.loads(raw_text[start : end + 1])


def evaluate_payload(payload: dict[str, Any]) -> dict[str, Any]:
    crops = payload.get("crops")
    if not isinstance(crops, list):
        crops = []

    crop_count = len(crops)
    useful_identifier_count = 0
    candidate_match_count = 0
    retrieval_reason_count = 0
    evidence_backed_decision_count = 0
    missing_signals: list[str] = []

    if crop_count < 1:
        return build_fail(
            stage_reached="stage_a_meaningful_extraction_failed",
            missing_signals=["crop_objects_empty"],
            blocker="no crops were produced",
            recommended_next_action="improve crop proposal until at least one crop is emitted",
            progress_state="semantic_stage_a_failed",
            summary="Stage A failed because no crops were produced.",
            crop_count=0,
            useful_identifier_count=0,
            candidate_match_count=0,
            retrieval_reason_count=0,
            evidence_backed_decision_count=0,
        )

    stage_a_passed = False
    for crop in crops:
        useful_ocr = is_useful_ocr(crop.get("ocr_text"))
        has_identifier = bool(normalize_text(crop.get("upc")))
        visual_signal = to_float(crop.get("visual_signal_strength"))
        blockers = normalize_list(crop.get("quality_blockers"))
        if useful_ocr or has_identifier or visual_signal >= 0.35:
            stage_a_passed = True
            useful_identifier_count += 1
        else:
            if "crop_too_wide_or_ambiguous" in blockers and "crop_too_wide_or_ambiguous" not in missing_signals:
                missing_signals.append("crop_too_wide_or_ambiguous")
            if "glare_obscures_label" in blockers and "glare_obscures_label" not in missing_signals:
                missing_signals.append("glare_obscures_label")
            if visual_signal < 0.35 and "visual_match_low_confidence" not in missing_signals:
                missing_signals.append("visual_match_low_confidence")

    if not stage_a_passed:
        if "useful_identifier_missing" not in missing_signals:
            missing_signals.insert(0, "useful_identifier_missing")
        return build_fail(
            stage_reached="stage_a_meaningful_extraction_failed",
            missing_signals=missing_signals or ["useful_identifier_missing"],
            blocker="no crop contained useful OCR, a barcode, or visual evidence above threshold",
            recommended_next_action="recover at least one barcode, useful OCR text, or strong visual signal from a crop",
            progress_state="semantic_stage_a_failed",
            summary="Stage A failed because extraction was semantically empty.",
            crop_count=crop_count,
            useful_identifier_count=0,
            candidate_match_count=0,
            retrieval_reason_count=0,
            evidence_backed_decision_count=0,
        )

    for crop in crops:
        candidate_matches = crop.get("candidate_matches")
        if isinstance(candidate_matches, list) and candidate_matches:
            candidate_match_count += 1
        retrieval_reason = normalize_text(crop.get("retrieval_failure_reason"))
        if retrieval_reason in SPECIFIC_RETRIEVAL_REASONS:
            retrieval_reason_count += 1

    if candidate_match_count < 1 and retrieval_reason_count < 1:
        return build_fail(
            stage_reached="stage_b_candidate_retrieval_failed",
            missing_signals=["candidate_list_empty_no_reason"],
            blocker="retrieval produced neither candidates nor a specific retrieval failure reason",
            recommended_next_action="emit candidate matches or set a concrete retrieval_failure_reason on each empty crop",
            progress_state="semantic_stage_b_failed",
            summary="Stage B failed because retrieval had no candidates and no reason.",
            crop_count=crop_count,
            useful_identifier_count=useful_identifier_count,
            candidate_match_count=0,
            retrieval_reason_count=0,
            evidence_backed_decision_count=0,
        )

    decisions = payload.get("decisions")
    if not isinstance(decisions, list):
        decisions = []

    for crop in crops:
        if decision_is_evidence_backed(crop.get("decision"), crop):
            evidence_backed_decision_count += 1
    for decision in decisions:
        if decision_is_evidence_backed(decision, None):
            evidence_backed_decision_count += 1

    final_action = normalize_action(decisions[0] if decisions else None)
    if final_action is None or evidence_backed_decision_count < 1:
        return build_fail(
            stage_reached="stage_c_evidence_backed_decision_failed",
            missing_signals=["decision_unsupported_by_evidence"],
            blocker="final decision is missing or unsupported by actual extracted evidence",
            recommended_next_action="attach decision_evidence that cites barcode, OCR, visual, or explicit blocker signals",
            progress_state="semantic_stage_c_failed",
            summary="Stage C failed because the final decision was not evidence-backed.",
            crop_count=crop_count,
            useful_identifier_count=useful_identifier_count,
            candidate_match_count=candidate_match_count,
            retrieval_reason_count=retrieval_reason_count,
            evidence_backed_decision_count=evidence_backed_decision_count,
        )

    return {
        "passed": True,
        "result": "pass",
        "stage_reached": "stage_c_evidence_backed_decision_passed",
        "missing_signals": [],
        "blocker": "none",
        "recommended_next_action": "none",
        "progress_state": "semantic_validation_passed",
        "summary": "Stage A/B/C passed with meaningful extraction, retrieval, and evidence-backed decisions.",
        "crop_count": crop_count,
        "useful_identifier_count": useful_identifier_count,
        "candidate_match_count": candidate_match_count,
        "retrieval_reason_count": retrieval_reason_count,
        "evidence_backed_decision_count": evidence_backed_decision_count,
    }


def build_fail(
    *,
    stage_reached: str,
    missing_signals: list[str],
    blocker: str,
    recommended_next_action: str,
    progress_state: str,
    summary: str,
    crop_count: int,
    useful_identifier_count: int,
    candidate_match_count: int,
    retrieval_reason_count: int,
    evidence_backed_decision_count: int,
) -> dict[str, Any]:
    return {
        "passed": False,
        "result": "fail",
        "stage_reached": stage_reached,
        "missing_signals": missing_signals,
        "blocker": blocker,
        "recommended_next_action": recommended_next_action,
        "progress_state": progress_state,
        "summary": summary,
        "crop_count": crop_count,
        "useful_identifier_count": useful_identifier_count,
        "candidate_match_count": candidate_match_count,
        "retrieval_reason_count": retrieval_reason_count,
        "evidence_backed_decision_count": evidence_backed_decision_count,
    }


def decision_is_evidence_backed(decision: object, crop: dict[str, Any] | None) -> bool:
    if not isinstance(decision, dict):
        return False
    action = normalize_action(decision)
    if action is None:
        return False
    evidence = normalize_list(decision.get("evidence"))
    if crop is not None and not evidence:
        evidence = normalize_list(crop.get("decision_evidence"))
    if not evidence:
        return False
    if action == "skip" and all(item.lower() in GENERIC_SKIP_EVIDENCE for item in evidence):
        return False
    return True


def is_useful_ocr(value: object) -> bool:
    text = normalize_text(value)
    if len(text) < 4:
        return False
    return any(ch.isalnum() for ch in text)


def normalize_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [normalize_text(item) for item in value if normalize_text(item)]


def normalize_text(value: object) -> str:
    return " ".join(str(value or "").strip().split())


def normalize_action(value: object) -> str | None:
    if not isinstance(value, dict):
        return None
    action = normalize_text(value.get("action")).lower()
    if action in BUY_ACTIONS | POSSIBLE_ACTIONS | SKIP_ACTIONS:
        return action
    return None


def to_float(value: object) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _print_and_exit(outcome: dict[str, Any], *, artifact_path: Path) -> int:
    print(f"passed={'true' if outcome['passed'] else 'false'}")
    print(f"result={outcome['result']}")
    print(f"stage_reached={outcome['stage_reached']}")
    print(f"missing_signals={','.join(outcome['missing_signals']) if outcome['missing_signals'] else 'none'}")
    print(f"blocker={outcome['blocker']}")
    print(f"recommended_next_action={outcome['recommended_next_action']}")
    print(f"progress_state={outcome['progress_state']}")
    print(f"artifact={artifact_path}")
    print(f"summary={outcome['summary']}")
    print(f"crop_count={outcome['crop_count']}")
    print(f"useful_identifier_count={outcome['useful_identifier_count']}")
    print(f"candidate_match_count={outcome['candidate_match_count']}")
    print(f"retrieval_reason_count={outcome['retrieval_reason_count']}")
    print(f"evidence_backed_decision_count={outcome['evidence_backed_decision_count']}")
    return 0 if outcome["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
