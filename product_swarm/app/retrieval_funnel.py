from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from app.utils.files import write_json


def write_retrieval_funnel_summary(job_dir: Path) -> Path:
    summary = build_retrieval_funnel_summary(job_dir)
    path = job_dir / "retrieval_funnel_summary.json"
    write_json(path, summary)
    return path


def build_retrieval_funnel_summary(job_dir: Path) -> dict[str, object]:
    events = _load_log_events(job_dir / "logs" / "job.jsonl")
    crops: dict[str, dict[str, object]] = defaultdict(lambda: {"engines": defaultdict(_empty_engine_summary)})
    for event in events:
        crop_id = str(event.get("crop_id") or "")
        if not crop_id:
            continue
        engine = str(event.get("engine") or "unknown")
        crop_summary = crops[crop_id]
        engine_summary = crop_summary["engines"][engine]
        name = str(event.get("event") or "")
        if name == "crop_ready":
            crop_summary["queries_generated"] = int(event.get("query_count") or 0)
        elif name == "engine_start":
            engine_summary["engine_started"] = True
        elif name == "page_load_outcome":
            if str(event.get("outcome")) == "loaded":
                engine_summary["search_pages_loaded"] += 1 if str(event.get("phase", "")).startswith("search") else 0
                engine_summary["candidate_pages_loaded"] += 1 if str(event.get("phase")) == "detail" else 0
        elif name == "result_links_harvested":
            engine_summary["raw_result_links_found"] += int(event.get("raw_result_links_found") or 0)
            engine_summary["links_kept_after_rerank"] += int(event.get("links_kept_after_rerank") or 0)
            engine_summary["raw_result_links_preview"] = event.get("raw_result_links_preview") or []
            engine_summary["kept_links_preview"] = event.get("kept_links_preview") or []
        elif name == "parser_outcome":
            engine_summary["parser_attempts"] += 1
            if str(event.get("outcome")) == "success":
                engine_summary["parser_successes"] += 1
            else:
                engine_summary["parser_failures"] += 1
                engine_summary["last_parser_failure_reason"] = str(event.get("reason") or "")
        elif name == "engine_ok":
            engine_summary["normalized_candidates_emitted"] += int(event.get("candidate_count") or 0)
        elif name == "crop_end":
            crop_summary["final_candidate_count"] = int(event.get("candidate_count") or 0)
    return {
        "job_id": job_dir.name,
        "crops": {
            crop_id: {
                **{k: v for k, v in crop_summary.items() if k != "engines"},
                "engines": {engine: dict(summary) for engine, summary in crop_summary["engines"].items()},
            }
            for crop_id, crop_summary in sorted(crops.items())
        },
    }


def _empty_engine_summary() -> dict[str, object]:
    return {
        "engine_started": False,
        "search_pages_loaded": 0,
        "raw_result_links_found": 0,
        "links_kept_after_rerank": 0,
        "candidate_pages_loaded": 0,
        "parser_attempts": 0,
        "parser_successes": 0,
        "parser_failures": 0,
        "normalized_candidates_emitted": 0,
        "last_parser_failure_reason": "",
        "raw_result_links_preview": [],
        "kept_links_preview": [],
    }


def _load_log_events(path: Path) -> list[dict[str, object]]:
    if not path.exists():
        return []
    events: list[dict[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            events.append(payload)
    return events
