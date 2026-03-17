# Implementation

## What Is Implemented

### Scanner API

Implemented in [scanner-api](/home/daniel/GlassesAI/scanner-api):

- FastAPI service in [main.py](/home/daniel/GlassesAI/scanner-api/main.py)
- shared scan pipeline in [scan_core.py](/home/daniel/GlassesAI/scanner-api/scan_core.py)
- local file runner in [scan_file.py](/home/daniel/GlassesAI/scanner-api/scan_file.py)
- runtime smoke tests in [smoke_test.py](/home/daniel/GlassesAI/scanner-api/smoke_test.py) and [handoff_smoke_test.py](/home/daniel/GlassesAI/scanner-api/handoff_smoke_test.py)

Implemented scanner endpoints:

- `GET /health`
- `POST /scan`
- `POST /scan-burst`
- `POST /scan-handoff`

Implemented scanner pipeline stages:

- image decode
- glare reduction
- deskew
- contour-based crop proposals
- center/quadrant fallback crops
- barcode extraction with multiple decode variants
- GS1-style barcode normalization
- placeholder OCR, lookup, confidence, and decision layers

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
- select newest image candidate
- download selected media
- submit structured JSON handoff to `scanner-api`

### Validation

Validated paths:

- scanner runtime smoke
- local file scan
- scanner handoff path
- bridge import path
- full local bridge-to-scanner smoke

Lint and typecheck status:

- Ruff passes
- mypy passes

## What Is Placeholder

- OCR extraction is still lightweight placeholder logic
- external lookup fan-out is placeholder logic
- confidence scoring is basic
- final hit/possible/skip decisions are still conservative
- real BLE transport is not the validated execution path yet

## What Is Proven

Proven today:

- the bridge/scanner contract works
- the bridge can fetch media and hand it to the scanner
- the scanner can process the handoff and return a structured response

Not proven yet:

- live device BLE control on Linux
- live transfer mode orchestration against real glasses
- stable product recognition on real shelf/product imagery
