# Run Tests

## Purpose

Run the project from the first local entrypoint through the current end-to-end bridge/scanner path.

## Order

### 1. Scanner runtime smoke

```bash
cd <repo-root>/scanner-api
.venv/bin/python smoke_test.py
```

Expected:

- scanner imports cleanly
- dependency report is returned
- preprocessing and crop proposal run

### 2. Scanner local file path

```bash
cd <repo-root>/scanner-api
.venv/bin/python scan_file.py \
  "../Test Photos/IMG_3810.jpg" \
  --dump-crops ./debug-crops
```

Expected:

- image decodes
- one or more crops are produced
- JSON result is returned
- current local benchmark image should produce multiple crops
- if no barcode/OCR/visual evidence is recovered, `meta.semantic_passed` should stay `false`
- blocked retrieval should report a specific reason such as `reference_corpus_missing`

### 3. Scanner handoff path

```bash
cd <repo-root>/scanner-api
.venv/bin/python handoff_smoke_test.py
```

Expected:

- `scan-handoff` path accepts structured JSON
- returned payload contains `handoff`

### 4. Bridge import path

```bash
cd <repo-root>
PYTHONPATH=bridge python3 - <<'PY'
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
cd <repo-root>
PYTHONPATH=. scanner-api/.venv/bin/python e2e_smoke_test.py
```

Expected:

- bridge fetches `/files/media.config`
- bridge downloads selected image
- bridge posts handoff JSON to scanner
- scanner returns structured result

### 6. Lint

```bash
cd <repo-root>
scanner-api/.venv/bin/ruff check scanner-api bridge/llm_bridge
```

Expected:

- all checks pass

### 7. Semantic validator

```bash
cd <repo-root>
.ai/bin/validate_multi_item_crop_semantics.py .ai/proofs/multi_item_crop_proposal_scan.txt
```

Expected:

- semantically empty but JSON-valid output returns `passed=false`
- `stage_reached` explains whether the failure was Stage A, B, or C
- `missing_signals`, `blocker`, and `recommended_next_action` are non-empty on failure

### 8. Typecheck

```bash
cd <repo-root>
PYTHONPATH=. scanner-api/.venv/bin/mypy scanner-api bridge/llm_bridge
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
