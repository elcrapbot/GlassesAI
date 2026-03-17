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
- optional per-crop Google Custom Search image lookups can search Amazon, Walmart, and Costco
- search misses are non-fatal and return empty candidate lists instead of crashing the scan
- response format is stable enough to build against

## Optional Retailer Search

If you want each detected crop to trigger retailer image search, set:

```bash
export GOOGLE_CUSTOM_SEARCH_KEY="your-api-key"
export GOOGLE_CUSTOM_SEARCH_CX="your-search-engine-id"
```

Behavior:

- one search pass is attempted per detected crop
- retailer targets are `amazon.com`, `walmart.com`, and `costco.com`
- queries are built from barcode, OCR text, brand, and model when available
- if a crop has no useful identifiers, search is skipped
- if Google returns no items, the crop result includes an empty `search_matches` list
- if the API is unavailable or misconfigured, the scanner still completes normally
- every lookup/search candidate now carries a confidence score
- any candidate with confidence `>= 0.60` is copied into `analysis_candidates` for that crop and into the top-level `further_analysis` list for downstream processing
- candidates can carry `current_price`, `regular_price`, and `sale_price`
- the effective `price` is chosen as the current sale price only when the promotion is clearly active and not conditional
- member-only or coupon-required sale prices are preserved as metadata but do not replace the effective base price automatically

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
