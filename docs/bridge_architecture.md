# Bridge Architecture

## Responsibility

The bridge service is responsible for:

- HeyCyan BLE transport
- big-data command framing
- transfer mode
- media import
- scanner API calls
- returning results to the operator flow

The bridge does not own product-detection or price-scoring logic.

## Current Implemented Path

The currently validated path is media-import first:

1. resolve transfer target
2. fetch `/files/media.config`
3. parse entries
4. choose the newest image candidate
5. download the image locally
6. submit `POST /scan-handoff` to `scanner-api`

Primary code lives in:

- [bigdata_protocol.py](/home/daniel/GlassesAI/bridge/llm_bridge/bigdata_protocol.py)
- [transfer_mode.py](/home/daniel/GlassesAI/bridge/llm_bridge/transfer_mode.py)
- [media_fetch.py](/home/daniel/GlassesAI/bridge/llm_bridge/media_fetch.py)
- [scanner_client.py](/home/daniel/GlassesAI/bridge/llm_bridge/scanner_client.py)

## Current Limitation

The bridge structure is ahead of live-device validation:

- protocol helpers are corrected and typed
- local fixture execution works
- live Linux BLE transport is not yet the proven path
