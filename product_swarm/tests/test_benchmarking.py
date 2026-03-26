from __future__ import annotations

import json
from pathlib import Path

from app.benchmarking import compare_benchmark_runs, write_benchmark_summary


def test_benchmark_summary_generation(tmp_path: Path) -> None:
    job_dir = tmp_path / "placeholder-run01"
    job_dir.mkdir()
    (job_dir / "final_result.json").write_text(
        json.dumps(
            {
                "job_id": "placeholder-run01",
                "source_image": "/tmp/placeholder.png",
                "num_crops": 2,
                "num_queries": 5,
                "num_engine_runs": 8,
                "top_products": [
                    {
                        "engine": "ocr_engine",
                        "confidence_tier": "ocr_only",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (job_dir / "retrieval_funnel_summary.json").write_text(
        json.dumps(
            {
                "engines": {
                    "amazon_engine": {"search_pages_loaded": 1, "candidate_pages_loaded": 0, "raw_result_links_found": 0, "normalized_candidates_emitted": 0},
                    "generic_web_engine": {"search_pages_loaded": 1, "candidate_pages_loaded": 1, "raw_result_links_found": 2, "normalized_candidates_emitted": 1},
                }
            }
        ),
        encoding="utf-8",
    )
    (job_dir / "browser_validation_summary.json").write_text(
        json.dumps({"browser_launch": {"outcome": "ready"}}),
        encoding="utf-8",
    )

    path = write_benchmark_summary(job_dir)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["num_crops"] == 2
    assert payload["raw_links_found"] == 2
    assert payload["normalized_candidates_emitted"] == 1
    assert payload["top_candidate_evidence_tier"] == "ocr_only"


def test_benchmark_compare_marks_meaningful_improvement(tmp_path: Path) -> None:
    output_dir = tmp_path
    baseline = output_dir / "img-run01"
    candidate = output_dir / "img-run02"
    baseline.mkdir()
    candidate.mkdir()
    (baseline / "benchmark_summary.json").write_text(
        json.dumps(
            {
                "job_id": "img-run01",
                "browser_backed_result": False,
                "normalized_candidates_emitted": 0,
                "browser_engines_with_page_loads": ["amazon_engine"],
                "top_candidate_evidence_tier": "ocr_only",
                "raw_links_found": 0,
            }
        ),
        encoding="utf-8",
    )
    (candidate / "benchmark_summary.json").write_text(
        json.dumps(
            {
                "job_id": "img-run02",
                "browser_backed_result": True,
                "normalized_candidates_emitted": 2,
                "browser_engines_with_page_loads": ["amazon_engine", "generic_web_engine"],
                "top_candidate_evidence_tier": "browser_candidate_confirmed",
                "raw_links_found": 4,
            }
        ),
        encoding="utf-8",
    )

    path = compare_benchmark_runs(output_dir, "img-run01", "img-run02")
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["meaningful_improvement"] is True
    assert payload["delta"]["normalized_candidates_emitted"] == 2
