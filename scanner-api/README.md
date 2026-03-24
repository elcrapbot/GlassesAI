# scanner-api

## Purpose

HTTP service for:

- image preprocessing
- product detection
- barcode extraction
- OCR extraction
- price lookup
- scoring and decision output

## Initial Scope

V1 should work on ordinary local test images before it is wired to the glasses.

## Planned Files

- `main.py`
- `glare.py`
- `detector.py`
- `barcode.py`
- `ocr_extractor.py`
- `lookup_engine.py`
- `local_cache.py`
- `confidence.py`
- `decision.py`
- `requirements.txt`
- `Dockerfile`
- `docker-compose.yml`

## Initial Endpoints

- `GET /health`
- `POST /scan`
- `POST /scan-burst`

## Current State

The first vertical slice is intentionally lightweight:

- image decode works
- glare reduction and deskew run
- detector produces multiple candidate crops when possible
- barcode and OCR feed local lookup first
- optional visual lookup can fall back from Google Lens to Bing Visual Search
- optional marketplace enrichment can query Amazon and Walmart provider adapters
- lookup misses are non-fatal and return empty candidate lists instead of crashing the scan
- response format is stable enough to build against

## OCR Runtime Note

OCR is still placeholder-grade and the EasyOCR backend is disabled by default on this machine because it was crashing the proof scan path in the current runtime.

If you explicitly want to try EasyOCR again, opt in:

```bash
export SCANNER_ENABLE_EASYOCR=1
```

Behavior:

- when `SCANNER_ENABLE_EASYOCR` is unset, OCR returns `ocr_engine=none` instead of crashing the scan
- barcode, visual lookup, and marketplace routing still run
- the scanner now prefers returning structured JSON with honest missing OCR signals over aborting mid-scan

## Visual Lookup

If you want crop-level visual lookup, set:

```bash
export SERPAPI_API_KEY="your-serpapi-key"
export BING_VISUAL_KEY="your-bing-visual-search-key"
```

Behavior:

- Google Lens is tried first when `SERPAPI_API_KEY` is set
- Bing Visual Search is used as the fallback when Google Lens is empty, weak, or unavailable
- `VISUAL_LOOKUP_IMAGE_URL` can be set to send a URL instead of inlining image bytes
- if both providers are unavailable or return no matches, the scanner still completes normally
- visual lookup results include `matches`, `top_match`, `confidence`, `rank_score`, `validation`, `decision`, and `reason`

## Marketplace Enrichment

If you want crop-level marketplace enrichment, set the provider flags and credentials:

```bash
export ENABLE_AMAZON_PROVIDER=1
export AMAZON_ACCESS_KEY="your-access-key"
export AMAZON_SECRET_KEY="your-secret-key"
export AMAZON_PARTNER_TAG="your-partner-tag"

export ENABLE_WALMART_PROVIDER=1
export WALMART_API_KEY="your-walmart-api-key"
```

Optional provider settings:

- `AMAZON_REGION` defaults to `us-east-1`
- `AMAZON_HOST` defaults to `webservices.amazon.com`
- `WALMART_CONSUMER_ID` is sent when present
- `MARKETPLACE_PROVIDER_ORDER` controls provider order and defaults to `amazon,walmart`

Behavior:

- marketplace enrichment is attempted only when the crop has enough signal to justify it
- query text is built from the best current candidate, visual lookup result, barcode, brand, model, and OCR text when available
- providers are skipped cleanly when credentials are missing, the query is empty, or the lookup is below threshold
- provider failures are non-fatal and return empty candidate lists instead of crashing the scan
- cached provider results are reused when available
- returned candidates carry normalized pricing fields including `current_price`, `regular_price`, `sale_price`, `price_type`, `member_only`, `coupon_required`, and `promo_active`
- the effective `price` prefers a clearly usable current price or sale price, while conditional sale pricing is preserved as metadata
- candidates are surfaced into scan ranking and `analysis_candidates` when their confidence is high enough

## Local Run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000
```

## Smoke Check

```bash
.venv/bin/python smoke_test.py
```

## File Scan Check

```bash
.venv/bin/python scan_file.py /path/to/image.jpg
.venv/bin/python scan_file.py /path/to/image.jpg --dump-crops ./debug-crops
```
