# scanner-api

## Purpose

`scanner-api` is the image-analysis service behind GlassesAI.

It is responsible for:

- decoding image input
- preprocessing and crop proposal
- barcode extraction
- OCR extraction
- visual retrieval fallback
- marketplace enrichment
- evidence scoring and final decision output

It does not own BLE, media transport, or device protocol logic.

## Current Module Layout

The scanner has been refactored into clearer layers:

- `main.py`: FastAPI entrypoints and request models
- `scan_core.py`: scan orchestration and top-level result assembly
- `scan_support.py`: scan helper utilities extracted from `scan_core.py`
- `barcode.py`, `ocr_extractor.py`, `quality.py`, `detector.py`: signal extraction
- `visual_lookup.py`, `visual_retrieval.py`, `visual_fusion.py`: retrieval and validation
- `retailer_search.py`: enrichment orchestration
- `marketplace_runtime.py`: provider/runtime helpers
- `marketplace_query_plan.py`: query construction
- `marketplace_lookup.py`: provider lookup, cache/live flow, and result shaping
- `provider_capabilities.py`: source-of-truth capability matrix for active providers
- `decision.py`, `confidence.py`, `evidence.py`: ranking and output logic

See [scanner_module_map.md](/home/daniel/GlassesAI/docs/scanner_module_map.md) for the short architecture note.

## HTTP Endpoints

- `GET /health`
- `POST /scan`
- `POST /scan-burst`
- `POST /scan-handoff`

`POST /scan-handoff` is the preferred bridge integration path.

## Current Runtime Behavior

The scanner currently does all of the following without crashing the scan on provider misses:

- decode image bytes or local file paths
- reduce glare and normalize crops
- propose multiple candidate crops
- decode barcodes from multiple image variants
- run OCR when enabled and safe for the current runtime
- run visual lookup when configured
- run marketplace enrichment when the crop has enough signal
- return structured per-crop diagnostics and decisions

## OCR Runtime Note

EasyOCR is disabled by default on this machine because it was unstable in the proof-scan path.

Enable it explicitly if you want to try it:

```bash
export SCANNER_ENABLE_EASYOCR=1
```

When OCR is disabled, the scanner still returns structured results with `ocr_engine=none`.

## Environment Configuration

The scanner automatically loads variables from `.env` using `python-dotenv`.
Manual shell sourcing is not required.

Example:

```bash
ENABLE_LLM_JUDGE=true
LLM_JUDGE_PROVIDER=openrouter
LLM_JUDGE_MODEL=stepfun/step-3.5-flash
OPENROUTER_API_KEY=...
```

Judge behavior:

- the OpenRouter judge only runs on ambiguous crops
- valid judge output now affects live crop selection, not just debug metadata
- judge `unresolved` forces the crop to remain unresolved
- judge brand/model corrections are blocked only for confirmed exact-barcode matches

## Visual Lookup Configuration

Set one or both of these if you want crop-level visual lookup:

```bash
export SERPAPI_API_KEY="your-serpapi-key"
export BING_VISUAL_KEY="your-bing-visual-search-key"
export VISUAL_LOOKUP_IMAGE_URL=""
```

Behavior:

- Google Lens via SerpAPI is tried first when `SERPAPI_API_KEY` is set
- Bing Visual Search is used as fallback when Google Lens is unavailable, weak, or empty
- `VISUAL_LOOKUP_IMAGE_URL` can be set when the runtime should send a URL instead of inline bytes
- if both providers are unavailable, the scan still completes with honest retrieval metadata

## Provider Capability Matrix

Capability status lives in [provider_capabilities.py](/home/daniel/GlassesAI/scanner-api/provider_capabilities.py).

Current intent:

- `amazon`: real retailer API path, useful when credentials are present
- `walmart`: real marketplace API path, broader and noisier than a curated retailer catalog
- `serpapi_google_lens`: real external visual corroboration path
- `bing_visual`: real external visual fallback
- `local_visual_retrieval`: placeholder only, disabled by default and not part of the active phase

## Marketplace Enrichment Configuration

Marketplace enrichment is optional and disabled by default.

Amazon:

```bash
export ENABLE_AMAZON_PROVIDER=1
export AMAZON_ACCESS_KEY="your-access-key"
export AMAZON_SECRET_KEY="your-secret-key"
export AMAZON_PARTNER_TAG="your-partner-tag"
export AMAZON_REGION="us-east-1"
export AMAZON_HOST="webservices.amazon.com"
```

Walmart:

```bash
export ENABLE_WALMART_PROVIDER=1
export WALMART_API_KEY="your-walmart-api-key"
export WALMART_CONSUMER_ID=""
```

Optional:

```bash
export MARKETPLACE_PROVIDER_ORDER="amazon,walmart"
```

Behavior:

- enrichment is attempted only when a crop has enough signal
- query planning uses barcode, brand, model, OCR text, visual output, and best candidate data when available
- missing credentials, empty queries, and provider failures are non-fatal
- cache hits, live lookups, and skip reasons are surfaced in crop metadata
- marketplace output is advisory signal, not identity proof by itself

## Local Run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000
```

## Validation Commands

Runtime smoke:

```bash
.venv/bin/python smoke_test.py
.venv/bin/python handoff_smoke_test.py
```

Single-image scan:

```bash
.venv/bin/python scan_file.py /path/to/image.jpg
.venv/bin/python scan_file.py /path/to/image.jpg --dump-crops ./debug-crops
```

Batch scan a folder and write per-image debug outputs:

```bash
.venv/bin/python run_batch_scan.py
.venv/bin/python run_batch_scan.py ../Test\ Photos
```

Behavior:

- default image source is `../photos`
- an optional positional argument overrides the image directory
- outputs are written to `../batch_outputs`
- `batch_summary.json` includes crop count plus judge-called, judge-applied, and unresolved totals

Benchmark a folder of real photos:

```bash
.venv/bin/python benchmark_scans.py ../Test\ Photos --output-dir ../artifacts/benchmarks/local --dump-crops
```

Suite and quality gates:

```bash
.venv/bin/pytest tests
.venv/bin/ruff check . ../bridge/llm_bridge ../e2e_smoke_test.py
PYTHONPATH=.. .venv/bin/mypy . ../bridge/llm_bridge
```
