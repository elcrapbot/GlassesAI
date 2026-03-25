# Scanner Architecture

## Responsibility

The scanner service is responsible for:

- preprocessing
- crop proposal
- barcode extraction
- OCR extraction
- visual retrieval fallback
- marketplace enrichment
- scoring and final decision output

It does not know about BLE, transfer mode, or device protocol details.

## Current Pipeline

The current execution path is:

1. decode image bytes or local handoff path
2. prepare whole-image and crop-level working images
3. reduce glare and deskew where useful
4. propose crops from contours and fallbacks
5. extract barcode, OCR, brand, model, and identifier signals
6. run visual retrieval and validation when configured
7. run marketplace enrichment when the crop has enough signal
8. compute router candidate ranking, conflict flags, and confidence band
9. invoke the OpenRouter judge on ambiguous crops when enabled
10. apply safe judge overrides and emit conservative decisions

## Current Module Split

- [scan_core.py](/home/daniel/GlassesAI/scanner-api/scan_core.py): orchestration and result assembly
- [scan_support.py](/home/daniel/GlassesAI/scanner-api/scan_support.py): extracted helper functions for crop prep, retrieval shaping, and result-state assembly
- [retailer_search.py](/home/daniel/GlassesAI/scanner-api/retailer_search.py): marketplace enrichment orchestration
- [retrieval_router.py](/home/daniel/GlassesAI/scanner-api/retrieval_router.py): router ranking, conflict detection, confidence banding, and safe judge merge
- [llm_judge.py](/home/daniel/GlassesAI/scanner-api/llm_judge.py): OpenRouter judge call and response parsing
- [marketplace_runtime.py](/home/daniel/GlassesAI/scanner-api/marketplace_runtime.py): provider/runtime utilities
- [marketplace_query_plan.py](/home/daniel/GlassesAI/scanner-api/marketplace_query_plan.py): query construction
- [marketplace_lookup.py](/home/daniel/GlassesAI/scanner-api/marketplace_lookup.py): cache/live/provider lookup flow

## Entry Points

- HTTP service: [main.py](/home/daniel/GlassesAI/scanner-api/main.py)
- shared execution path: [scan_core.py](/home/daniel/GlassesAI/scanner-api/scan_core.py)
- local runner: [scan_file.py](/home/daniel/GlassesAI/scanner-api/scan_file.py)
- benchmark runner: [benchmark_scans.py](/home/daniel/GlassesAI/scanner-api/benchmark_scans.py)
- batch runner: [run_batch_scan.py](/home/daniel/GlassesAI/scanner-api/run_batch_scan.py)

## Main Limitation

The scanner path is structurally cleaner and test-protected, but the main remaining weakness is still evidence quality on real images:

- unreliable barcode/OCR recovery on poor photos
- heuristic-heavy calibration under weak evidence
- marketplace matches that are useful but not trustworthy by themselves
- limited benchmark-backed proof on real-world image sets

Integration-facing response details are defined in [scanner_contract.md](/home/daniel/GlassesAI/docs/scanner_contract.md).
