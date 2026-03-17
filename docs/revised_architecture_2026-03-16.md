# GlassesAI Revised Architecture

As of March 16, 2026, 19:32 EDT

This replaces the older architecture note in `/home/daniel/Downloads/Untitled.txt`, which was mostly a target design. This document reflects the code and coordination system that actually exist in the repo now.

## What Changed Since We Started

The original note assumed a broader production stack:

- YOLO segmentation for product detection
- BoxMOT burst deduplication
- EasyOCR / PaddleOCR as the active OCR path
- Go-UPC, Barcode Lookup API, and Amazon PA-API as active lookup sources
- SQLite-backed price cache as the main local lookup path
- a direct `/scan`-centric architecture as the main seam

The current implemented system is narrower but real:

- product crops come from contour-based detection plus fallback crops, not YOLO
- OCR is still placeholder extraction, not a production OCR model
- barcode extraction exists, but for glasses photos it is treated as fallback-only in practice
- lookup currently uses:
  - local JSON catalog lookup
  - optional Google Custom Search image queries limited to Amazon, Walmart, and Costco
- candidate scoring and downstream analysis routing exist
- pricing normalization now supports:
  - `current_price`
  - `regular_price`
  - `sale_price`
  - promo condition flags
- the main integration seam is now `POST /scan-handoff`, not just direct upload
- a coordination layer now exists under `.ai/`:
  - shared state
  - heartbeat
  - execution board
  - watchdog

## Current System Shape

```text
HeyCyan device or fixture
  -> bridge/llm_bridge
  -> local media download
  -> POST /scan-handoff
  -> scanner-api
  -> structured crop + decision response
  -> operator or companion workflow
```

## Bridge Layer

The bridge remains responsible for transport and media movement only.

Responsibilities:

- protocol framing
- transfer target resolution
- media list fetch
- media selection
- local media download
- scanner handoff submission

Primary files:

- [bigdata_protocol.py](/home/daniel/GlassesAI/bridge/llm_bridge/bigdata_protocol.py)
- [media_fetch.py](/home/daniel/GlassesAI/bridge/llm_bridge/media_fetch.py)
- [scanner_client.py](/home/daniel/GlassesAI/bridge/llm_bridge/scanner_client.py)

Current state:

- fixture-based bridge-to-scanner flow works
- live BLE/device validation is still pending

## Scanner Layer

The scanner owns image understanding and decision output.

Current execution path:

1. decode image bytes or handoff path
2. reduce glare
3. deskew
4. propose crops from contours
5. add center/quadrant fallback crops when needed
6. extract barcode details from image variants
7. extract placeholder OCR identifiers
8. run local lookup first
9. optionally run retailer-limited Google image search per crop
10. score all candidates
11. route higher-confidence candidates into downstream analysis
12. emit conservative `hit`, `possible`, or `skip` decisions

Primary files:

- [main.py](/home/daniel/GlassesAI/scanner-api/main.py)
- [scan_core.py](/home/daniel/GlassesAI/scanner-api/scan_core.py)
- [detector.py](/home/daniel/GlassesAI/scanner-api/detector.py)
- [barcode.py](/home/daniel/GlassesAI/scanner-api/barcode.py)
- [ocr_extractor.py](/home/daniel/GlassesAI/scanner-api/ocr_extractor.py)
- [lookup_engine.py](/home/daniel/GlassesAI/scanner-api/lookup_engine.py)
- [retailer_search.py](/home/daniel/GlassesAI/scanner-api/retailer_search.py)
- [confidence.py](/home/daniel/GlassesAI/scanner-api/confidence.py)
- [decision.py](/home/daniel/GlassesAI/scanner-api/decision.py)

## What Is Real and Working

Verified working without current known runtime failure:

- scanner service endpoints
- local scan execution path
- bridge-to-scanner handoff seam
- live Gemini review artifact generation
- live Qwen review artifact generation
- multimodal Gemini image review
- candidate confidence routing for downstream analysis
- price normalization fields for conditional sale pricing
- shared execution board, heartbeat, and watchdog tooling

## What Is Still Planned or Partial

These were target ideas in the old file but are not the actual production state yet:

- YOLO-based product detection
- BoxMOT burst deduplication
- production OCR
- real retailer page parsing
- structured retailer price scraping
- unified high-value identifier route from OCR labels
- async offloading of the full scan pipeline
- core module test suite
- bridge protocol test suite

## Current Architecture Risks

Highest remaining gaps:

- crop quality is still heuristic and needs M2 work
- OCR depth is still weak on realistic glasses photos
- barcode-first assumptions do not hold on most glasses images
- retailer search is only a candidate generator, not a product-page truth source
- live retailer pricing extraction is not implemented yet
- module-level tests are still missing

## Current Production-Readiness Interpretation

The system is no longer just an idea pile. It has:

- a working bridge/scanner seam
- a runnable scanner path
- real review tooling
- real coordination tooling for the March 24 deadline

It is not yet production-ready because the highest-risk correctness items are still open:

- crop quality
- handoff contract clarity
- async safety
- barcode correctness
- core tests
- bridge tests

## Next Architecture Move

The next architecture step should not be another big redesign.

It should be:

1. finish M2 crop generation and deduplication
2. keep the current scanner seam stable
3. add the OCR-driven high-value identifier path Gemini recommended
4. only then deepen retailer matching and pricing extraction
