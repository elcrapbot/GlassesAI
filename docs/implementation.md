# Implementation

## What Is Implemented

### Scanner API

Implemented in [scanner-api](/home/daniel/GlassesAI/scanner-api):

- FastAPI service in [main.py](/home/daniel/GlassesAI/scanner-api/main.py)
- scan orchestration in [scan_core.py](/home/daniel/GlassesAI/scanner-api/scan_core.py)
- extracted scan helpers in [scan_support.py](/home/daniel/GlassesAI/scanner-api/scan_support.py)
- marketplace enrichment orchestration in [retailer_search.py](/home/daniel/GlassesAI/scanner-api/retailer_search.py)
- marketplace runtime/query/lookup modules in [marketplace_runtime.py](/home/daniel/GlassesAI/scanner-api/marketplace_runtime.py), [marketplace_query_plan.py](/home/daniel/GlassesAI/scanner-api/marketplace_query_plan.py), and [marketplace_lookup.py](/home/daniel/GlassesAI/scanner-api/marketplace_lookup.py)
- local runners in [scan_file.py](/home/daniel/GlassesAI/scanner-api/scan_file.py), [smoke_test.py](/home/daniel/GlassesAI/scanner-api/smoke_test.py), [handoff_smoke_test.py](/home/daniel/GlassesAI/scanner-api/handoff_smoke_test.py), and [benchmark_scans.py](/home/daniel/GlassesAI/scanner-api/benchmark_scans.py)
- judge client in [llm_judge.py](/home/daniel/GlassesAI/scanner-api/llm_judge.py)
- batch runner in [run_batch_scan.py](/home/daniel/GlassesAI/scanner-api/run_batch_scan.py)

Implemented scanner endpoints:

- `GET /health`
- `POST /scan`
- `POST /scan-burst`
- `POST /scan-handoff`

Implemented scanner pipeline stages:

- image decode
- glare reduction and image preparation
- contour-based and fallback crop proposal
- barcode extraction with multiple decode variants
- OCR extraction with safe runtime gating
- visual lookup fallback
- marketplace enrichment with provider gating, query planning, caching, and non-fatal provider failures
- crop-level OpenRouter judge override for ambiguous router results
- evidence shaping, confidence scoring, and final decision output

### Bridge

Implemented in [bridge/llm_bridge](/home/daniel/GlassesAI/bridge/llm_bridge):

- protocol helpers in [bigdata_protocol.py](/home/daniel/GlassesAI/bridge/llm_bridge/bigdata_protocol.py)
- transfer targeting in [transfer_mode.py](/home/daniel/GlassesAI/bridge/llm_bridge/transfer_mode.py)
- media import in [media_fetch.py](/home/daniel/GlassesAI/bridge/llm_bridge/media_fetch.py)
- scanner handoff client in [scanner_client.py](/home/daniel/GlassesAI/bridge/llm_bridge/scanner_client.py)

Implemented bridge behaviors:

- resolve host/base URL
- fetch `/files/media.config`
- parse media entries
- select the newest image candidate
- download selected media
- submit structured JSON handoff to `scanner-api`

### Validation

Validated paths:

- scanner runtime smoke
- local file scan
- scanner handoff path
- bridge import path
- full local bridge-to-scanner smoke
- scanner benchmark runner over local image sets
- focused router/judge regression slice covering override behavior and barcode protection

Lint and typecheck status:

- Ruff passes
- mypy passes

Test status:

- `scanner-api/tests` currently passes locally

## What Is Still Prototype-Grade

- OCR interpretation and identifier extraction on real packaging
- confidence calibration under weak evidence
- marketplace trust policy for near-matches and conditional pricing
- real-photo benchmark coverage and expected-outcome baselining
- live-device BLE transport as the main validated execution path

## What Is Proven

Proven today:

- the bridge/scanner contract works
- the bridge can fetch media and hand it to the scanner
- the scanner can process the handoff and return structured output
- the judge override path can change live crop selection outcomes instead of only debug metadata
- the current refactored scanner architecture is protected by unit tests, Ruff, and mypy

Not proven yet:

- dependable real-world product recognition across messy photos
- calibrated confidence on weak or ambiguous evidence
- stable product-grade marketplace trustworthiness
- live BLE orchestration as the primary day-to-day execution path
