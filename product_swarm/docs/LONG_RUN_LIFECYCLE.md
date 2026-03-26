# Long-Run Lifecycle

This repo has two real terminal paths for browser-backed image jobs:

1. Success
- `final_result.json` exists
- `browser_validation_summary.json` exists
- DB job status is `completed`
- `jobs.completed_at` is set
- `logs/job.jsonl` includes:
  - `result_write_start`
  - `result_write_success`
  - `terminal_status_update`

2. Failure
- `failure_summary.json` exists
- `browser_validation_summary.json` exists
- traceback exists at `artifacts/runtime/failures/traceback.txt`
- DB job status is `failed`
- `jobs.failed_at` is set
- `logs/job.jsonl` includes:
  - `exception_caught`
  - `failure_finalized`
  - `terminal_status_update`

## What Was Wrong

Long browser-backed runs could leave the DB row in `running` when the process exited before normal completion. That made real runs hard to trust.

The main gaps were:
- success terminalization was ad hoc
- failure terminalization only handled ordinary exceptions
- signal/interruption paths could bypass final job-state updates
- browser validation summaries were not guaranteed on failure

## What Was Fixed

- shared success finalization via `Persistence.finalize_job_success(...)`
- shared failure finalization via `Persistence.finalize_job_failure(...)`
- `jobs.completed_at` added to SQLite
- direct mode now catches `BaseException`, not just `Exception`
- CLI installs `SIGINT`/`SIGTERM` handlers so bounded runs finalize as failed instead of staying `running`
- result writing and terminal status updates are now logged explicitly

## Real Evidence

`IMG_3801.JPG` produced both terminal outcomes:

- `IMG_3801-6a0d8ea09b-run06`
  - timed run
  - terminal DB status: `failed`
  - left:
    - `failure_summary.json`
    - `browser_validation_summary.json`
    - traceback artifact

- `IMG_3801-6a0d8ea09b-run07`
  - longer run
  - terminal DB status: `completed`
  - left:
    - `final_result.json`
    - `browser_validation_summary.json`
    - `completed_at`

## Remaining Constraint

The browser-backed path is now terminally reliable, but product quality is still weak for `IMG_3801.JPG`: the run completed with only an OCR-derived candidate and no confirmed retailer/product-page matches.
