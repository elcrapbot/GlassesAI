import json
from pathlib import Path

from app.browser_validation import (
    build_browser_validation_summary,
    write_browser_validation_summary,
)


def test_browser_validation_summary_aggregates_logs_and_candidates(tmp_path: Path) -> None:
    job_dir = tmp_path / "job-1"
    logs_dir = job_dir / "logs"
    logs_dir.mkdir(parents=True)
    (logs_dir / "job.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"event": "job_started", "browser_validation_mode": True}),
                json.dumps(
                    {
                        "event": "browser_launch",
                        "outcome": "failed",
                        "reason": "browser_launch_failed",
                        "executable_path": "/usr/bin/chromium",
                        "error": "RuntimeError",
                        "error_message": "browser died immediately",
                        "diagnostics_path": "data/job-1/artifacts/runtime/browser_launch/launch_diagnostics.json",
                        "launch_config": {"profile_name": "baseline", "args": ["--no-sandbox"]},
                    }
                ),
                json.dumps({"event": "page_load_outcome", "engine": "amazon_engine", "outcome": "loaded"}),
                json.dumps({"event": "page_load_outcome", "engine": "amazon_engine", "outcome": "error"}),
                json.dumps({"event": "gatekeeper_decision", "engine": "amazon_engine", "status": "blocked", "reason": "authorization_or_bot_gate"}),
                json.dumps({"event": "navigation_retry", "engine": "amazon_engine"}),
                json.dumps({"event": "parser_outcome", "engine": "amazon_engine", "outcome": "success"}),
                json.dumps({"event": "parser_outcome", "engine": "generic_web_engine", "outcome": "failure"}),
            ]
        ),
        encoding="utf-8",
    )
    (job_dir / "final_result.json").write_text(
        json.dumps(
            {
                "job_id": "job-1",
                "crop_results": [
                    {
                        "candidates": [
                            {"engine": "amazon_engine", "raw_confidence": 0.45},
                            {"engine": "amazon_engine", "raw_confidence": 0.55},
                            {"engine": "generic_web_engine", "raw_confidence": 0.35},
                        ]
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    summary = build_browser_validation_summary(job_dir)
    assert summary["browser_validation_mode"] is True
    assert summary["browser_launch"]["outcome"] == "failed"
    assert summary["browser_launch"]["reason"] == "browser_launch_failed"
    assert summary["browser_launch"]["error_message"] == "browser died immediately"
    assert summary["browser_launch"]["launch_config"]["profile_name"] == "baseline"
    assert summary["page_load_outcomes"]["loaded"] == 1
    assert summary["page_load_outcomes"]["error"] == 1
    assert summary["gatekeeper_decisions"]["authorization_or_bot_gate"] == 1
    assert summary["retry_counts_by_engine"]["amazon_engine"] == 1
    assert summary["parser_success_by_engine"]["amazon_engine"] == 1
    assert summary["parser_failure_by_engine"]["generic_web_engine"] == 1
    assert summary["engine_confidence_summaries"]["amazon_engine"]["candidate_count"] == 2


def test_write_browser_validation_summary_creates_artifact(tmp_path: Path) -> None:
    job_dir = tmp_path / "job-2"
    (job_dir / "logs").mkdir(parents=True)
    (job_dir / "logs" / "job.jsonl").write_text("", encoding="utf-8")
    path = write_browser_validation_summary(job_dir)
    assert path.exists()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["job_id"] == "job-2"
