# GlassesAI Handoff

## Current State

We are splitting the work into two lanes:

- YeOldeBot Codex:
  - protocol extraction
  - architecture
  - command mapping
- El Codex:
  - captures
  - logs
  - hardware-ground-truth

## What Changed

- created shared collaboration structure in `GlassesAI`
- established the three shared control files:
  - `TODO.md`
  - `PROTOCOL_NOTES.md`
  - `HANDOFF.md`
- established standard capture format for cross-machine handoff
- added `notes/COMMAND_WORKSHEET.md`
- identified likely MAC response path via `ClassBluetoothResponse`
- successfully downloaded and ran `jadx`
- decompiled `LargeDataHandler`, `CommandHandle`, request beans, and core response classes
- confirmed big-data frame structure and multiple exact action codes

## Evidence

- extracted Android AAR points to:
  - service `6e40fff0-b5a3-f393-e0a9-e50e24dcca9e`
  - write `6e400002-b5a3-f393-e0a9-e50e24dcca9e`
  - notify/read `6e400003-b5a3-f393-e0a9-e50e24dcca9e`
- app code confirms:
  - `/files/media.config`
  - `/files/<filename>`
- `GlassModelControlResponse` exposes:
  - counts for image/video/record
  - `p2pIp`
  - work type and error fields
- `ClassBluetoothResponse` exposes:
  - `btAddress`
  - `btName`
- `LargeDataHandler` write path appears to target a second UUID family:
  - service `de5bf728-d711-4e47-af26-65e3012a5dc7`
  - notify `de5bf729-d711-4e47-af26-65e3012a5dc7`
  - write `de5bf72a-d711-4e47-af26-65e3012a5dc7`
- `LargeDataHandler.addHeader` builds frames as:
  - `0xBC`
  - command byte
  - payload length
  - CRC16
  - payload
- exact high-level action codes now known for battery, device info, classic Bluetooth/MAC, glasses control, heartbeat, wear, AI voice, volume, thumbnails, and OTA/Wi-Fi write path
- exact payloads now known for:
  - battery
  - device info
  - classic Bluetooth/MAC
  - wear support
  - AI voice read/write
  - wear read/write
  - heartbeat
  - thumbnails
  - OTA/Wi-Fi string write path

## Next Ask For El

- continue separate evidence gathering if useful, but protocol extraction no longer depends on immediate battery capture
- prioritize only hardware validation once we choose to test command routing on a real device

## Next Ask For YeOldeBot

- continue extraction for unresolved `glassesControl` sub-command meanings
- validate which operations truly use `6e40...` versus `de5b...`
- isolate any MAC-specific public API path above `syncClassicBluetooth`
- prepare the first minimal Linux proof-of-connection plan


## 2026-03-15: YeOldeBot Protocol Extraction Update

### What changed

- extracted Android command IDs and request/response structure from the AAR on this machine
- confirmed battery command ID and battery response offsets
- confirmed version request and glass-model-control request constructor layouts

### Evidence

- battery command constant: `0x03`
- version command constant: `0x93`
- glass-model-control command constant: `0x3E`
- battery parser reads battery at notify byte `6` and charging flag at byte `7`
- generic request builder writes command key at byte `0`, subData at byte `1+`, then appends CRC
- `GlassModelControlReq` constructor builds `subData = [0x02, arg0, arg1]`

### Next ask for El

- when capture evidence appears, keep the full write bytes and full notify bytes intact
- for transfer-mode or MAC-related captures, do not trim leading bytes before handoff
- if El finds any public method-body decompilation or payload bytes for `glassesControl`, `writeIpToSoc`, `syncHeartBeat`, `getDeviceMacAddress`, `getDeviceMedia`, or `openWifiWithMode`, append it to shared notes with exact source context


## 2026-03-15: Follow-on Extraction Update

### What changed

- recovered response layouts for device info and glass-model control from Android classes on this machine
- confirmed fixed request frame length is `16` bytes
- identified an older glass-model response path that formats a six-byte Wi-Fi MAC

### Evidence

- `DeviceInfoResponse` uses four 2-byte string lengths at offsets `7..14`, then decodes UTF-8 version strings from byte `15+`
- newer `GlassModelControlResponse` uses `dataType = byte[7]` with branches for work mode, P2P IP, media counts, video settings, and audio duration
- older `GlassModelControlResp` uses `dataType = byte[1]` and formats `wifiMac` from bytes `4..9`
- request frames are fixed at `16` bytes with checksum written at the last byte

### Next ask for El

- prioritize transfer-mode captures because they are likely to expose `dataType == 3` (P2P IP readiness) and `dataType == 4` (media counts)
- if any MAC-related action is available, preserve full notify bytes because the old parser expects six MAC bytes in-body, not a formatted string from the device
- if heartbeat or assistant signaling captures appear, keep the full frame including any leading selector bytes and trailing checksum byte


## 2026-03-15: Big-Data Framing Update

### What changed

- recovered the big-data envelope layout and byte order from `LargeDataHandler.addHeader(...)`
- mapped additional big-data command types and payloads for heartbeat, OTA URL, AI voice, wear check, and thumbnails
- confirmed Android demo payloads for transfer mode, media count, and assistant-stop control

### Evidence

- big-data frames start with `0xBC`, then `cmdType`, then little-endian payload length and little-endian payload CRC16, then payload
- mapped command types:
  - `0x41` glassesControl
  - `0x42` battery
  - `0x43` device info
  - `0x44` AI voice wake
  - `0x45` heartbeat
  - `0x46` wear check
  - `0x48` AI voice play
  - `0xFC` writeIpToSoc
  - `0xFD` thumbnails
- Android demo confirms:
  - transfer mode payload `[0x02, 0x01, 0x04]`
  - media count payload `[0x02, 0x04]`
  - assistant-stop payload `[0x02, 0x01, 0x0B]`

### Next ask for El

- if transfer-mode traffic is captured, keep the full frame so we can verify whether logs expose the `0xBC` envelope or only the inner payload
- if any notify shows `loadData[6] == 0x08` or `0x09`, preserve the whole byte array exactly as seen
- if the glasses are connected over USB and still send BLE/Wi-Fi events, note whether transfer mode causes a USB profile change or only BLE/P2P state changes


## 2026-03-15: Search Compression Update

### What changed

- compressed the external search results into design guidance
- shifted the documentation posture from "find another better SDK" to "use the decompiled AAR as source of truth and external OUDMON-family docs as corroboration"
- removed the immediate packet-capture dependency from the shared TODO

### Evidence

- the strongest external protocol match remains:
  - `https://colmi.puxtril.com/bigdata/`
- public HeyCyan-specific source quality still ranks:
  - `ebowwa/HeyCyanSmartGlassesSDK`
  - `FerSaiyan/Alternative-HeyCyan-App-and-SDK`
  - `DineshKumarCLG/vision-app`
- broad web and Mandarin searches did not surface a cleaner upstream SDK or better OEM protocol drop

### Next ask for El

- search only for concrete payload, parser, or decompilation evidence
- prioritize:
  - `de5bf728-d711-4e47-af26-65e3012a5dc7`
  - `0xBC CRC16 de5bf72a`
  - `ClassBluetoothResponse`
  - `GlassModelControlResponse`
  - `OUDMON big data BLE`
- deprioritize generic HeyCyan branding searches unless they expose new binary artifacts, method bodies, or packet logs


## 2026-03-15: `glassesControl` Mapping Update

### What changed

- mapped app-level `glassesControl` byte arrays to concrete behaviors from public sample apps
- promoted `glassesControl` as the first real modification surface for Linux-side work

### Evidence

- public sample app calls confirm:
  - `[0x02,0x01,0x01]` photo
  - `[0x02,0x01,0x02]` video
  - `[0x02,0x01,0x04]` transfer mode / Wi-Fi P2P bring-up
  - `[0x02,0x01,0x08]` audio
  - `[0x02,0x01,0x0B]` assistant stop
  - `[0x02,0x01,0x0F]` reset P2P
  - `[0x02,0x04]` media counts query

### Next ask for El

- if searching externally, prioritize anything that explains the semantics of:
  - `dataType == 1`
  - `dataType == 3`
  - `dataType == 4`
  - `0x0B` assistant stop
  - `0x0F` reset P2P
- if any public logs or decompilations mention `loadData[6] == 0x08` or `0x09`, preserve that context exactly


## 2026-03-15: Scanner API Vertical Slice

### What changed

- created the first working `scanner-api` vertical slice
- added real endpoints for:
  - `GET /health`
  - `POST /scan`
  - `POST /scan-burst`
- implemented lightweight preprocessing and stable response contracts

### Evidence

- new files under `/home/daniel/GlassesAI/scanner-api/`:
  - `main.py`
  - `glare.py`
  - `detector.py`
  - `barcode.py`
  - `ocr_extractor.py`
  - `lookup_engine.py`
  - `local_cache.py`
  - `confidence.py`
  - `decision.py`
- `python3 -m compileall /home/daniel/GlassesAI/scanner-api` passes

### Implications

- the project now has a real backend spine to build on
- the next backend work is integration depth, not scaffolding:
  - real detector
  - real barcode extraction
  - real OCR
  - real lookup/cache
- bridge work can now target a stable HTTP contract instead of a blank backend


## 2026-03-15: Scanner Runtime Enablement

### What changed

- created a local virtualenv for `scanner-api`
- installed the current runtime dependencies
- added a smoke test script
- confirmed the runtime now sees OpenCV, NumPy, pyzbar, and zxingcpp

### Evidence

- virtualenv:
  - `/home/daniel/GlassesAI/scanner-api/.venv`
- smoke command:
  - `.venv/bin/python smoke_test.py`
- smoke output confirms:
  - `opencv: True`
  - `numpy: True`
  - `pyzbar: True`
  - `zxingcpp: True`
  - `easyocr: False`

### Implications

- barcode extraction can now move from theoretical to actual testing
- OCR is still the next heavyweight dependency decision
- the shortest next scanner improvement is:
  - add real barcode-focused validation
  - then decide whether to pull in EasyOCR or use a lighter interim OCR path


## 2026-03-15: Local File Scan Validation

### What changed

- replaced the detector whole-image stub with a contour-based crop proposal pass
- added `scan_file.py` for local-image pipeline testing
- added barcode-source diagnostics and optional crop dumping

### Evidence

- new local command:
  - `.venv/bin/python scan_file.py /path/to/image.jpg --dump-crops ./debug-crops`
- validated against:
  - `/home/daniel/Downloads/IMG_3754.JPG`
- result:
  - runtime dependencies loaded
  - `crop_count: 1`
  - `upc: null`
  - dumped crop written to:
    - `/home/daniel/GlassesAI/scanner-api/debug-crops/IMG_3754_crop_0.jpg`

### Implications

- the scanner can now be exercised on real files without HTTP
- the current failure mode is no longer "missing packages"
- the next useful work is:
  - inspect/debug crop quality on real product photos
  - improve detector proposals
  - add OCR after we have suitable image fixtures


## 2026-03-15: Bridge Protocol Correction

### What changed

- reviewed the delivered bridge code under `/home/daniel/GlassesAI/bridge`
- corrected `llm_bridge.bigdata_protocol` to match the decompiled SDK notes

### Evidence

- fixed frame layout to:
  - `0xBC`
  - command byte
  - 2-byte little-endian payload length
  - 2-byte CRC field
  - payload at byte offset `6`
- fixed command ids and request payloads:
  - classic Bluetooth / MAC command is `46` (`0x2E`), not `0x44`
  - battery request payload is `00 00`
  - device info request payload is `00 00`
  - classic Bluetooth request payload is `00`
- fixed response assumptions:
  - battery fields align to payload bytes `0..1` after frame parsing
  - classic Bluetooth uses MAC bytes first, then name length and name
  - glasses-control P2P IP data type is `3`, not `8`

### Validation

- `python3 -m compileall /home/daniel/GlassesAI/bridge/llm_bridge` passes

### Implications

- the bridge protocol helpers are now much closer to the source-of-truth notes
- integration should depend on the corrected `bigdata_protocol.py`, not the original delivered version


## 2026-03-15: Scanner Contract Stabilization

### What changed

- extracted the scanner pipeline into `scanner-api/scan_core.py`
- removed duplicate scan logic between HTTP and file-runner paths
- added a formal scanner contract doc for bridge integration

### Evidence

- new file:
  - `/home/daniel/GlassesAI/scanner-api/scan_core.py`
- new doc:
  - `/home/daniel/GlassesAI/docs/scanner_contract.md`
- `main.py` and `scan_file.py` now both call the same core scan function

### Validation

- compile passes for:
  - `main.py`
  - `scan_core.py`
  - `scan_file.py`
- local file scan still runs against:
  - `/home/daniel/Downloads/IMG_3754.JPG`

### Contract For Bridge

- bridge should rely on:
  - `summary_speech`
  - `meta.error`
  - `meta.crop_count`
  - `crops[*].upc`
  - `crops[*].barcode_source`
  - `crops[*].decision`
- bridge should not assume OCR or lookup fields are populated in V1


## 2026-03-15: Scanner Handoff Endpoint

### What changed

- added a dedicated bridge-facing endpoint:
  - `POST /scan-handoff`
- scanner now accepts structured JSON handoff payloads with `image_path` instead of forcing the bridge to mimic multipart upload

### Evidence

- new request model in:
  - `/home/daniel/GlassesAI/scanner-api/main.py`
- new smoke test:
  - `/home/daniel/GlassesAI/scanner-api/handoff_smoke_test.py`
- local handoff smoke test passes against:
  - `/home/daniel/Downloads/IMG_3754.JPG`

### Contract For Bridge

- preferred bridge HTTP target is now:
  - `POST /scan-handoff`
- required key:
  - `image_path`
- recommended schema:
  - `schema_version = scanner-handoff-v1`
  - plus source and selection metadata
- response shape is the same scanner result plus a top-level echoed `handoff` object
