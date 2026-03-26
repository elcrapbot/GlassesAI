from __future__ import annotations

import json
from pathlib import Path


def write_benchmark_summary(job_dir: Path) -> Path:
    summary = build_benchmark_summary(job_dir)
    path = job_dir / "benchmark_summary.json"
    path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return path


def build_benchmark_summary(job_dir: Path) -> dict[str, object]:
    final_result = _load_json(job_dir / "final_result.json")
    funnel = _load_json(job_dir / "retrieval_funnel_summary.json")
    failure = _load_json(job_dir / "failure_summary.json")
    browser_validation = _load_json(job_dir / "browser_validation_summary.json")
    log_metrics = _load_log_metrics(job_dir / "logs" / "job.jsonl")

    engines = funnel.get("engines", {}) if isinstance(funnel, dict) else {}
    browser_engine_names = ("amazon_engine", "china_engine", "generic_web_engine")
    browser_with_page_loads = [
        name
        for name in browser_engine_names
        if _engine_metric(engines, name, "search_pages_loaded") + _engine_metric(engines, name, "candidate_pages_loaded") > 0
    ]
    if not browser_with_page_loads:
        browser_with_page_loads = list(log_metrics["browser_engines_with_page_loads"])
    normalized_candidates_emitted = sum(_engine_metric(engines, name, "normalized_candidates_emitted") for name in engines)
    if not normalized_candidates_emitted:
        normalized_candidates_emitted = int(log_metrics["normalized_candidates_emitted"])
    raw_links_found = sum(_engine_metric(engines, name, "raw_result_links_found") for name in engines)
    if not raw_links_found:
        raw_links_found = int(log_metrics["raw_links_found"])
    top_products = final_result.get("top_products", []) if isinstance(final_result, dict) else []
    top_candidate = top_products[0] if top_products else {}
    top_engine = str(top_candidate.get("engine") or "")
    top_tier = str(top_candidate.get("confidence_tier") or _infer_tier(top_engine))

    status = "completed" if final_result else ("failed" if failure else "running")
    return {
        "job_id": job_dir.name,
        "source_image": str(final_result.get("source_image") or failure.get("source_image") or ""),
        "status": status,
        "num_crops": int(final_result.get("num_crops") or log_metrics["num_crops"]),
        "num_queries": int(final_result.get("num_queries") or log_metrics["num_queries"]),
        "num_engine_runs": int(final_result.get("num_engine_runs") or log_metrics["num_engine_runs"]),
        "browser_engines_with_page_loads": browser_with_page_loads,
        "raw_links_found": raw_links_found,
        "normalized_candidates_emitted": normalized_candidates_emitted,
        "top_candidate_engine": top_engine,
        "top_candidate_evidence_tier": top_tier,
        "ocr_only_result": bool(top_engine == "ocr_engine" or top_tier == "ocr_only"),
        "browser_backed_result": bool(top_engine and top_engine != "ocr_engine"),
        "browser_launch_outcome": str(browser_validation.get("browser_launch", {}).get("outcome") or ""),
        "failure_error_type": str(failure.get("error_type") or ""),
    }


def compare_benchmark_runs(output_dir: Path, baseline_job_id: str, candidate_job_id: str) -> Path:
    baseline_dir = output_dir / baseline_job_id
    candidate_dir = output_dir / candidate_job_id
    baseline_path = _ensure_benchmark_summary(baseline_dir)
    candidate_path = _ensure_benchmark_summary(candidate_dir)
    baseline = _load_json(baseline_path)
    candidate = _load_json(candidate_path)
    comparison = {
        "baseline_job_id": baseline_job_id,
        "candidate_job_id": candidate_job_id,
        "baseline": baseline,
        "candidate": candidate,
        "delta": {
            "raw_links_found": int(candidate.get("raw_links_found") or 0) - int(baseline.get("raw_links_found") or 0),
            "normalized_candidates_emitted": int(candidate.get("normalized_candidates_emitted") or 0)
            - int(baseline.get("normalized_candidates_emitted") or 0),
            "browser_engine_page_load_count": len(candidate.get("browser_engines_with_page_loads", []))
            - len(baseline.get("browser_engines_with_page_loads", [])),
        },
        "meaningful_improvement": bool(
            int(candidate.get("normalized_candidates_emitted") or 0) > int(baseline.get("normalized_candidates_emitted") or 0)
            or (not baseline.get("browser_backed_result") and candidate.get("browser_backed_result"))
            or _tier_rank(str(candidate.get("top_candidate_evidence_tier") or ""))
            > _tier_rank(str(baseline.get("top_candidate_evidence_tier") or ""))
        ),
    }
    path = output_dir / candidate_job_id / f"benchmark_compare_to_{baseline_job_id}.json"
    path.write_text(json.dumps(comparison, indent=2), encoding="utf-8")
    return path


def _ensure_benchmark_summary(job_dir: Path) -> Path:
    path = job_dir / "benchmark_summary.json"
    if path.exists():
        return path
    return write_benchmark_summary(job_dir)


def _engine_metric(engines: dict[str, object], name: str, metric: str) -> int:
    payload = engines.get(name, {})
    if not isinstance(payload, dict):
        return 0
    return int(payload.get(metric) or 0)


def _infer_tier(top_engine: str) -> str:
    if not top_engine:
        return "none"
    if top_engine == "ocr_engine":
        return "ocr_only"
    return "browser_candidate_confirmed"


def _tier_rank(value: str) -> int:
    ordering = {
        "none": 0,
        "ocr_only": 1,
        "ocr_plus_weak_browser": 2,
        "weak_browser_only": 2,
        "browser_candidate_confirmed": 3,
        "multi_engine_agreement": 4,
    }
    return ordering.get(value, 0)


def _load_json(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _load_log_metrics(path: Path) -> dict[str, object]:
    if not path.exists():
        return {
            "num_crops": 0,
            "num_queries": 0,
            "num_engine_runs": 0,
            "raw_links_found": 0,
            "normalized_candidates_emitted": 0,
            "browser_engines_with_page_loads": [],
        }
    num_crops = 0
    num_queries = 0
    num_engine_runs = 0
    raw_links_found = 0
    normalized_candidates_emitted = 0
    browser_engines_with_page_loads: set[str] = set()
    browser_engine_names = {"amazon_engine", "china_engine", "generic_web_engine"}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        if payload.get("event") == "crop_ready":
            num_crops += 1
            num_queries += int(payload.get("query_count") or 0)
        elif payload.get("event") == "engine_start":
            num_engine_runs += 1
        elif payload.get("event") == "result_links_harvested":
            raw_links_found += int(payload.get("raw_result_links_found") or 0)
        elif payload.get("event") == "engine_ok":
            normalized_candidates_emitted += int(payload.get("candidate_count") or 0)
        elif payload.get("event") == "page_load_outcome" and payload.get("outcome") == "loaded":
            engine = str(payload.get("engine") or "")
            if engine in browser_engine_names:
                browser_engines_with_page_loads.add(engine)
    return {
        "num_crops": num_crops,
        "num_queries": num_queries,
        "num_engine_runs": num_engine_runs,
        "raw_links_found": raw_links_found,
        "normalized_candidates_emitted": normalized_candidates_emitted,
        "browser_engines_with_page_loads": sorted(browser_engines_with_page_loads),
    }
