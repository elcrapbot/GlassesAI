from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

from app.utils.files import write_json


def write_browser_validation_summary(job_dir: Path, *, browser_validation_mode: bool | None = None) -> Path:
    summary = build_browser_validation_summary(job_dir, browser_validation_mode=browser_validation_mode)
    path = job_dir / "browser_validation_summary.json"
    write_json(path, summary)
    return path


def build_browser_validation_summary(job_dir: Path, *, browser_validation_mode: bool | None = None) -> dict[str, object]:
    events = _load_log_events(job_dir / "logs" / "job.jsonl")
    final_result = _load_json_if_exists(job_dir / "final_result.json")
    page_load_outcomes: Counter[str] = Counter()
    gatekeeper_decisions: Counter[str] = Counter()
    parser_success_by_engine: Counter[str] = Counter()
    parser_failure_by_engine: Counter[str] = Counter()
    retry_counts_by_engine: Counter[str] = Counter()
    dead_end_counts_by_engine: Counter[str] = Counter()
    engine_confidence: dict[str, list[float]] = defaultdict(list)
    browser_launch: dict[str, object] = {
        "outcome": "unknown",
        "reason": "not_logged",
        "executable_path": "",
        "error": "",
        "error_message": "",
        "diagnostics_path": "",
        "launch_config": {},
    }

    for event in events:
        name = str(event.get("event") or "")
        engine = str(event.get("engine") or "unknown")
        if name == "browser_launch":
            browser_launch = {
                "outcome": str(event.get("outcome") or "unknown"),
                "reason": str(event.get("reason") or "unknown"),
                "executable_path": str(event.get("executable_path") or ""),
                "error": str(event.get("error") or ""),
                "error_message": str(event.get("error_message") or ""),
                "diagnostics_path": str(event.get("diagnostics_path") or ""),
                "launch_config": event.get("launch_config") if isinstance(event.get("launch_config"), dict) else {},
            }
        elif name == "page_load_outcome":
            outcome = str(event.get("outcome") or "unknown")
            page_load_outcomes[outcome] += 1
        elif name == "gatekeeper_decision":
            reason = str(event.get("reason") or "unknown")
            gatekeeper_decisions[reason] += 1
            if str(event.get("status") or "") != "ready":
                dead_end_counts_by_engine[engine] += 1
        elif name == "navigation_retry":
            retry_counts_by_engine[engine] += 1
        elif name == "parser_outcome":
            outcome = str(event.get("outcome") or "unknown")
            if outcome == "success":
                parser_success_by_engine[engine] += 1
            else:
                parser_failure_by_engine[engine] += 1

    for crop_result in final_result.get("crop_results", []):
        if not isinstance(crop_result, dict):
            continue
        for candidate in crop_result.get("candidates", []):
            if not isinstance(candidate, dict):
                continue
            engine = str(candidate.get("engine") or "unknown")
            try:
                score = float(candidate.get("raw_confidence") or 0.0)
            except (TypeError, ValueError):
                score = 0.0
            engine_confidence[engine].append(score)

    return {
        "job_id": final_result.get("job_id") or job_dir.name,
        "browser_validation_mode": browser_validation_mode if browser_validation_mode is not None else bool(_find_flag(events, "browser_validation_mode")),
        "browser_launch": browser_launch,
        "page_load_outcomes": dict(page_load_outcomes),
        "gatekeeper_decisions": dict(gatekeeper_decisions),
        "dead_end_counts_by_engine": dict(dead_end_counts_by_engine),
        "retry_counts_by_engine": dict(retry_counts_by_engine),
        "parser_success_by_engine": dict(parser_success_by_engine),
        "parser_failure_by_engine": dict(parser_failure_by_engine),
        "engine_confidence_summaries": {
            engine: {
                "candidate_count": len(scores),
                "avg_raw_confidence": round(sum(scores) / len(scores), 3) if scores else 0.0,
                "max_raw_confidence": round(max(scores), 3) if scores else 0.0,
            }
            for engine, scores in sorted(engine_confidence.items())
        },
        "known_limitations": [
            "Public-site selectors are best-effort and may drift.",
            "Blocked or degraded pages can still produce zero candidates even when navigation succeeds.",
            "This summary measures observed outcomes, not product-match correctness.",
        ],
    }


def _load_log_events(path: Path) -> list[dict[str, object]]:
    if not path.exists():
        return []
    events: list[dict[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            events.append(parsed)
    return events


def _load_json_if_exists(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _find_flag(events: list[dict[str, object]], key: str) -> bool:
    for event in events:
        if key in event:
            return bool(event.get(key))
    return False
