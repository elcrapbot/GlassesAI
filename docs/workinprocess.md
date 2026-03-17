# Work In Process

## Current State

The project is past scaffolding and transport-contract debugging.

Working now:

- scanner service endpoints
- bridge media import path
- bridge-to-scanner handoff
- local end-to-end smoke
- lint and typecheck

Current bottleneck:

- scanner signal quality on realistic product images

## Active Problems

### 1. Product detection quality

The scanner now proposes multiple crops, but the fallback path is still broad and scene-heavy on weak images.

### 2. OCR and lookup depth

OCR and lookup are still placeholders, so even when barcode extraction works the final decision remains conservative.

### 3. Live-device bridge validation

The bridge package is structured, but live BLE control and transfer-mode proof on Linux are still pending.

## Immediate Focus

1. improve crop quality and selection
2. strengthen barcode-first results
3. add a first real lookup path
4. only then push harder on OCR

## Recently Finished

- corrected bridge protocol layer
- added `POST /scan-handoff`
- unified HTTP and local scanner execution behind one scan core
- added and reran full end-to-end smoke
- got barcode extraction working on a difficult local test image

## Next Likely Wins

- better test fixtures with real product photos
- barcode-backed lookup for meaningful hits
- ranking/filtering of crop candidates before OCR
