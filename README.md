# GlassesAI

## Purpose

Build a practical smart-glasses workflow in two separate layers:

- `scanner-api`: image analysis and decision backend
- `bridge/llm_bridge`: HeyCyan-specific transfer, media-import, and scanner handoff layer

## Current Status

The project now has a working local end-to-end path:

1. a bridge fixture fetches `media.config`
2. the bridge downloads the selected image
3. the bridge posts structured JSON to `scanner-api`
4. the scanner returns a structured result

Current limitation:

- transport and handoff plumbing are working
- scanner signal quality on real product images is still the main bottleneck

## Top-Level Layout

```text
GlassesAI/
  scanner-api/
  bridge/
    llm_bridge/
  docs/
  artifacts/
  captures/
  notes/
  handoff/
```

## Key Files

- project runbook: [run_tests.md](/home/daniel/GlassesAI/docs/run_tests.md)
- walkthrough: [walkthrough.md](/home/daniel/GlassesAI/docs/walkthrough.md)
- implementation status: [implementation.md](/home/daniel/GlassesAI/docs/implementation.md)
- system design: [system_architecture.md](/home/daniel/GlassesAI/docs/system_architecture.md)
- current work: [workinprocess.md](/home/daniel/GlassesAI/docs/workinprocess.md)
- scanner contract: [scanner_contract.md](/home/daniel/GlassesAI/docs/scanner_contract.md)
- protocol notes: [PROTOCOL_NOTES.md](/home/daniel/GlassesAI/PROTOCOL_NOTES.md)
- command worksheet: [COMMAND_WORKSHEET.md](/home/daniel/GlassesAI/notes/COMMAND_WORKSHEET.md)

## Source Of Truth

- protocol facts and command notes live in [PROTOCOL_NOTES.md](/home/daniel/GlassesAI/PROTOCOL_NOTES.md)
- bridge command detail lives in [COMMAND_WORKSHEET.md](/home/daniel/GlassesAI/notes/COMMAND_WORKSHEET.md)
- bridge/scanner API shape lives in [scanner_contract.md](/home/daniel/GlassesAI/docs/scanner_contract.md)

## Working Entry Points

- scanner service: [main.py](/home/daniel/GlassesAI/scanner-api/main.py)
- local scanner runner: [scan_file.py](/home/daniel/GlassesAI/scanner-api/scan_file.py)
- bridge handoff client: [scanner_client.py](/home/daniel/GlassesAI/bridge/llm_bridge/scanner_client.py)
- end-to-end smoke: [e2e_smoke_test.py](/home/daniel/GlassesAI/e2e_smoke_test.py)

## Build Order

1. make `scanner-api` reliable on local images
2. keep `bridge/llm_bridge` aligned to the corrected protocol layer
3. maintain the bridge-to-scanner handoff contract
4. improve lookup and OCR so the scanner can return meaningful hits
