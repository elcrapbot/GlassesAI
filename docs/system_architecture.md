# System Architecture

## Overview

GlassesAI is split into two runtime layers with a strict seam between them:

1. `bridge/llm_bridge`
2. `scanner-api`

The bridge owns HeyCyan-specific behavior. The scanner owns image understanding and decision output.

## Data Flow

```text
HeyCyan device or fixture
  -> transfer/media host
  -> bridge/llm_bridge
  -> POST /scan-handoff
  -> scanner-api
  -> structured result
```

## Bridge Responsibilities

The bridge layer is responsible for:

- protocol framing
- transfer-target resolution
- media list fetch
- media selection
- local media download
- scanner handoff submission

The bridge should not implement product understanding logic.

Primary files:

- [bigdata_protocol.py](/home/daniel/GlassesAI/bridge/llm_bridge/bigdata_protocol.py)
- [transfer_mode.py](/home/daniel/GlassesAI/bridge/llm_bridge/transfer_mode.py)
- [media_fetch.py](/home/daniel/GlassesAI/bridge/llm_bridge/media_fetch.py)
- [scanner_client.py](/home/daniel/GlassesAI/bridge/llm_bridge/scanner_client.py)

## Scanner Responsibilities

The scanner layer is responsible for:

- image decode
- preprocessing
- crop proposal
- barcode extraction
- OCR extraction
- lookup fan-out
- confidence scoring
- decision output

The scanner should not know about BLE, transfer mode, or glasses protocol details.

Primary files:

- [main.py](/home/daniel/GlassesAI/scanner-api/main.py)
- [scan_core.py](/home/daniel/GlassesAI/scanner-api/scan_core.py)
- [detector.py](/home/daniel/GlassesAI/scanner-api/detector.py)
- [barcode.py](/home/daniel/GlassesAI/scanner-api/barcode.py)

## Contract Surface

The current integration seam is `POST /scan-handoff`.

The bridge sends:

- `image_path`
- `filename`
- source metadata
- media selection metadata

The scanner returns:

- `summary_speech`
- `meta`
- `crops`
- `decisions`

See [scanner_contract.md](/home/daniel/GlassesAI/docs/scanner_contract.md).

## Current Execution Model

Current validated execution is fixture-based rather than live-device BLE:

- local HTTP media fixture
- local image download
- local scanner HTTP handoff

This is intentional. It keeps the scanner and bridge contract stable while live-device transport remains under active protocol work.
