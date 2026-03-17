# Bin Scanner Adaptation Plan

## Verdict

The architecture in `/home/daniel/Downloads/Untitled.txt` and `/home/daniel/Downloads/Untitled(1).txt` is directionally right.

The backend pipeline is sound:

- preprocess image
- detect products
- extract barcode and OCR
- fan out lookups
- score
- speak only the high-value hits

The part that must change is the glasses integration layer.

## What To Keep

- FastAPI backend
- image preprocessing pipeline
- product detection and crop queue
- barcode plus OCR extraction
- async lookup engine
- local cache
- confidence and threshold decision layer
- TTS response model

## What To Change

### 1. Replace the generic transport assumption

Do not design around:

- "JPEG burst via BLE or WiFi to companion app"

Design around the protocol we have actually recovered:

- BLE control path for mode changes and session control
- `glassesControl([0x02,0x01,0x04])` to enter transfer mode
- device reports transfer/IP state through big-data responses and/or device notify
- media fetched over HTTP from:
  - `/files/media.config`
  - `/files/<filename>`

### 2. Split the system into two services

The backend scanner and the glasses bridge should be separate components.

#### Service A: `scanner-api`

Responsibilities:

- accept image(s)
- run CV / OCR / lookup pipeline
- return structured hit decisions

Interfaces:

- `POST /scan`
- `POST /scan-burst`
- `GET /health`

#### Service B: `glasses-bridge`

Responsibilities:

- BLE connect / notify / write
- enter transfer mode
- wait for P2P/IP readiness
- fetch `media.config`
- download image/audio/video files
- select latest candidate image(s)
- forward those image(s) to `scanner-api`
- convert result into spoken or displayed response flow

Interfaces:

- CLI for development
- later: local daemon or desktop app

## Recommended Runtime Architecture

```text
HeyCyan Glasses
  -> BLE big-data control (`de5b...`)
  -> transfer mode (`glassesControl([0x02,0x01,0x04])`)
  -> HTTP media server (`/files/media.config`)

glasses-bridge
  -> pulls latest capture(s)
  -> filters / selects usable image
  -> sends image(s) to scanner-api

scanner-api
  -> glare reduction
  -> deskew
  -> product detection
  -> barcode / OCR
  -> pricing lookup
  -> confidence / threshold decision

glasses-bridge
  -> receives decision
  -> triggers response path
```

## Why This Split Is Better

- It keeps computer-vision dependencies out of the BLE/protocol layer.
- It lets us test the scanner on laptop photos before the glasses are reliable.
- It makes it possible to swap the backend model stack without touching device transport.
- It matches the current reality: the glasses are a transport and capture device, not the compute host.

## Revised Build Order

### Phase 1: Build the scanner without the glasses

Goal:

- prove the bin-store value pipeline on ordinary images first

Deliverables:

- `scanner-api/`
- `Dockerfile`
- `docker-compose.yml`
- test image folder
- cache and lookup plumbing

Exit criteria:

- a local image can produce:
  - `hit`
  - `possible`
  - `skip`

### Phase 2: Build the glasses bridge for media import

Goal:

- make the glasses deliver image files reliably

Deliverables:

- BLE connect and notify support
- transfer-mode trigger
- IP readiness handling
- `media.config` downloader
- latest-image selection logic

Exit criteria:

- the bridge can fetch at least one newly captured image from the glasses on demand

### Phase 3: Connect bridge to scanner

Goal:

- take the newest glasses image and run the scanner pipeline automatically

Deliverables:

- bridge-to-API client
- image selection policy
- response formatting

Exit criteria:

- capture -> import -> scan -> result works end to end

### Phase 4: Add operator UX

Goal:

- make it usable in the field

Deliverables:

- command to scan latest capture
- optional burst mode
- debounce / cooldown logic
- spoken summary output

## Concrete First Repo Layout

```text
GlassesAI/
  scanner-api/
    main.py
    glare.py
    detector.py
    barcode.py
    ocr_extractor.py
    lookup_engine.py
    local_cache.py
    confidence.py
    decision.py
    requirements.txt
    Dockerfile
    docker-compose.yml

  glasses-bridge/
    bridge_cli.py
    ble_transport.py
    bigdata_protocol.py
    transfer_mode.py
    media_fetch.py
    scanner_client.py
    response_flow.py

  docs/
    protocol.md
    scanner_architecture.md
    bridge_architecture.md
```

## Immediate Technical Decisions

### Backend

- Python is fine for V1.
- FastAPI is fine.
- Keep the async lookup engine.
- Keep local SQLite cache.

### Detection

- Start with YOLO segmentation only if we already have example photos.
- If not, stub detection with whole-image barcode/OCR first to shorten time-to-first-result.
- Add segmentation after the lookup/scoring loop is proven.

### OCR

- Start with CPU-safe defaults.
- Do not assume GPU on the first working version.
- Keep PaddleOCR as an upgrade path, not a day-one dependency.

### Glasses

- First target still image import, not live streaming.
- Use transfer mode plus HTTP download.
- Do not try to force full image upload over BLE first.

## Product Risks

- The scanner pipeline is heavy; naive V1 latency may be too slow for real-time use.
- Bin-store scenes are cluttered; detection quality may be the main failure point.
- Price lookup quality may be weaker than barcode/OCR quality.
- The glasses may not offer a clean response-output path immediately, so early V1 may speak results from the host rather than through the glasses.

## Best Next Step

Build `scanner-api` first against local test images while protocol extraction continues for the bridge.

That is the shortest path to a real, testable system without blocking on every glasses unknown.
