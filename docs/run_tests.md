# Run Tests

## Purpose

Run the project from the first local entrypoint through the current end-to-end bridge/scanner path.

## Order

### 1. Scanner runtime smoke

```bash
/home/daniel/GlassesAI/scanner-api/.venv/bin/python \
  /home/daniel/GlassesAI/scanner-api/smoke_test.py
```

Expected:

- scanner imports cleanly
- dependency report is returned
- preprocessing and crop proposal run

### 2. Scanner local file path

```bash
/home/daniel/GlassesAI/scanner-api/.venv/bin/python \
  /home/daniel/GlassesAI/scanner-api/scan_file.py \
  /home/daniel/Downloads/IMG_3754.JPG \
  --dump-crops /home/daniel/GlassesAI/scanner-api/debug-crops
```

Expected:

- image decodes
- one or more crops are produced
- JSON result is returned
- current local benchmark image should produce multiple crops
- current local benchmark image may recover barcode `1588913761141`

### 3. Scanner handoff path

```bash
/home/daniel/GlassesAI/scanner-api/.venv/bin/python \
  /home/daniel/GlassesAI/scanner-api/handoff_smoke_test.py
```

Expected:

- `scan-handoff` path accepts structured JSON
- returned payload contains `handoff`

### 4. Bridge import path

```bash
PYTHONPATH=/home/daniel/GlassesAI/bridge python3 - <<'PY'
import llm_bridge
from llm_bridge import bigdata_protocol, media_fetch, scanner_client, transfer_mode
print('imports_ok', bool(llm_bridge), bool(bigdata_protocol), bool(media_fetch), bool(scanner_client), bool(transfer_mode))
PY
```

Expected:

- all bridge modules import

### 5. Full local bridge-to-scanner smoke

Requires local HTTP bind capability.

```bash
PYTHONPATH=/home/daniel/GlassesAI \
  /home/daniel/GlassesAI/scanner-api/.venv/bin/python \
  /home/daniel/GlassesAI/e2e_smoke_test.py
```

Expected:

- bridge fetches `/files/media.config`
- bridge downloads selected image
- bridge posts handoff JSON to scanner
- scanner returns structured result

### 6. Lint

```bash
/home/daniel/GlassesAI/scanner-api/.venv/bin/ruff check \
  /home/daniel/GlassesAI/scanner-api \
  /home/daniel/GlassesAI/bridge/llm_bridge
```

Expected:

- all checks pass

### 7. Typecheck

```bash
PYTHONPATH=/home/daniel/GlassesAI \
  /home/daniel/GlassesAI/scanner-api/.venv/bin/mypy \
  /home/daniel/GlassesAI/scanner-api \
  /home/daniel/GlassesAI/bridge/llm_bridge
```

Expected:

- no issues found

## Current Known Output

Current local end-to-end smoke returns:

- local file exists: `true`
- selected filename: `20260315_210000_item.jpg`
- scanner delivered: `true`
- scanner HTTP status: `200`
- summary speech: `"Skip."`

That means the current breakage is no longer transport or contract. It is scanner signal quality on real images.
