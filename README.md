# GlassesAI

## Purpose

GlassesAI is split into two runtime layers:

- `scanner-api`: image understanding, evidence gathering, ranking, and decision output
- `bridge/llm_bridge`: media import, transfer helpers, and scanner handoff

The bridge owns device- and transport-specific behavior. The scanner owns product understanding.

## Current Status

The project has a working local bridge-to-scanner path:

1. fetch `media.config`
2. download the selected image
3. submit a structured handoff payload to `scanner-api`
4. return structured scanner output

The codebase has also been refactored into clearer seams:

- scanner orchestration in `scanner-api/scan_core.py`
- scan helper utilities in `scanner-api/scan_support.py`
- marketplace enrichment orchestration in `scanner-api/retailer_search.py`
- marketplace runtime, query planning, and provider lookup split into dedicated modules

Recent scanner additions:

- OpenRouter crop judge integration in `scanner-api/llm_judge.py`
- router/judge merge logic in `scanner-api/retrieval_router.py`
- batch runner with per-image judge stats in `scanner-api/run_batch_scan.py`

Current limitation:

- transport and contract plumbing are working
- real-photo reliability and confidence calibration are still the main product bottlenecks

## Top-Level Layout

```text
GlassesAI/
  scanner-api/
  bridge/
    llm_bridge/
  docs/
  artifacts/
  captures/
  handoff/
  notes/
```

## Key Docs

- project runbook: [run_tests.md](/home/daniel/GlassesAI/docs/run_tests.md)
- benchmark workflow: [benchmark_workflow.md](/home/daniel/GlassesAI/docs/benchmark_workflow.md)
- system design: [system_architecture.md](/home/daniel/GlassesAI/docs/system_architecture.md)
- scanner architecture: [scanner_architecture.md](/home/daniel/GlassesAI/docs/scanner_architecture.md)
- scanner module map: [scanner_module_map.md](/home/daniel/GlassesAI/docs/scanner_module_map.md)
- implementation status: [implementation.md](/home/daniel/GlassesAI/docs/implementation.md)
- scanner contract: [scanner_contract.md](/home/daniel/GlassesAI/docs/scanner_contract.md)
- protocol notes: [PROTOCOL_NOTES.md](/home/daniel/GlassesAI/PROTOCOL_NOTES.md)
- current product gaps: [missingpieces.md](/home/daniel/GlassesAI/missingpieces.md)

## Working Entry Points

- scanner service: [main.py](/home/daniel/GlassesAI/scanner-api/main.py)
- local scanner runner: [scan_file.py](/home/daniel/GlassesAI/scanner-api/scan_file.py)
- benchmark runner: [benchmark_scans.py](/home/daniel/GlassesAI/scanner-api/benchmark_scans.py)
- batch runner: [run_batch_scan.py](/home/daniel/GlassesAI/scanner-api/run_batch_scan.py)
- bridge handoff client: [scanner_client.py](/home/daniel/GlassesAI/bridge/llm_bridge/scanner_client.py)
- full bridge-to-scanner smoke: [e2e_smoke_test.py](/home/daniel/GlassesAI/e2e_smoke_test.py)

## Validation Status

Current local validation target:

- `scanner-api/.venv/bin/ruff check scanner-api bridge/llm_bridge e2e_smoke_test.py`
- `PYTHONPATH=. scanner-api/.venv/bin/mypy scanner-api bridge/llm_bridge`
- `scanner-api/.venv/bin/pytest scanner-api/tests`
- targeted router/judge regression slice:
  `scanner-api/.venv/bin/pytest scanner-api/tests/test_retrieval_router.py scanner-api/tests/test_judge_affects_selection.py scanner-api/tests/test_scan_core_visual_rollout.py scanner-api/tests/test_run_batch_scan.py -q`

The targeted router/judge regression slice currently passes locally with `36 passed`.

## Build Order

1. keep the bridge-to-scanner contract stable
2. improve scanner reliability on real product photos
3. calibrate confidence and marketplace usage against saved benchmark artifacts
4. keep README, env docs, and architecture notes aligned with the refactored code
