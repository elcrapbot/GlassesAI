# Scanner Architecture

## Responsibility

The scanner service is responsible for:

- preprocessing
- detection
- barcode extraction
- OCR extraction
- lookup fan-out
- scoring
- final decision output

The scanner does not know about BLE, transfer mode, or HeyCyan protocol details.

## Current Pipeline

The current execution path is:

1. decode image bytes or local handoff path
2. reduce glare
3. deskew
4. propose crops from contours
5. add center/quadrant fallback crops when needed
6. decode barcodes from multiple image variants
7. run placeholder OCR and lookup
8. score and emit a conservative decision

## Entry Points

- HTTP service: [main.py](/home/daniel/GlassesAI/scanner-api/main.py)
- shared execution path: [scan_core.py](/home/daniel/GlassesAI/scanner-api/scan_core.py)
- local runner: [scan_file.py](/home/daniel/GlassesAI/scanner-api/scan_file.py)

## Current Limitation

The scanner path is stable, but the strongest remaining weakness is not code structure. It is evidence quality:

- weak product fixtures
- placeholder lookup
- placeholder OCR

Integration-facing response details are defined in:

- [scanner_contract.md](/home/daniel/GlassesAI/docs/scanner_contract.md)
