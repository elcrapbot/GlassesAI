# GlassesAI TODO

## Current Done

- [x] Decompile Android AAR with `jadx`
- [x] Correct the bridge protocol helper layer
- [x] Build `scanner-api` into a real local image pipeline
- [x] Add `POST /scan-handoff`
- [x] Build local bridge media fetch and scanner handoff flow
- [x] Add and rerun full end-to-end smoke
- [x] Get Ruff and mypy green across scanner and bridge code
- [x] Improve crop proposals beyond single full-frame fallback
- [x] Recover at least one normalized barcode on the current local benchmark image

## In Progress

- [ ] Finish the protocol worksheet for battery, version, MAC, media counts, transfer mode, and heartbeat
- [ ] Tighten docs around the `de5b...` big-data path as the primary modification target
- [ ] Improve scanner signal quality on realistic product images
- [ ] Replace placeholder lookup behavior with a first real lookup path

## Next

- [ ] Add better real-world image fixtures
- [ ] Rank crop candidates before OCR
- [ ] Add a barcode-backed lookup result path
- [ ] Improve OCR extraction only after barcode-first flow is stronger
- [ ] Validate `bridge/llm_bridge` against live-device transfer mode

## Later

- [ ] Build a minimal Linux BLE probe
- [ ] Implement live `get_version`
- [ ] Implement live `get_battery`
- [ ] Implement live `get_mac`
- [ ] Implement live `get_media_counts`
- [ ] Add keepalive / heartbeat execution
- [ ] Build AI bridge path
