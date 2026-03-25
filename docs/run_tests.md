# Run Tests

## Purpose

Run the project from scanner-only validation through the current local bridge-to-scanner path.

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
- if barcode/OCR/retrieval evidence is weak, output still stays structured and honest

### 3. Scanner handoff path

```bash
cd <repo-root>/scanner-api
.venv/bin/python handoff_smoke_test.py
```

Expected:

- `scan-handoff` accepts structured JSON
- returned payload contains `handoff`

### 4. Scanner benchmark workflow

```bash
cd <repo-root>/scanner-api
.venv/bin/python benchmark_scans.py \
  "../Test Photos" \
  --output-dir "../artifacts/benchmarks/local" \
  --dump-crops
```

Expected:

- per-image JSON results under `results/`
- optional crop dumps under `crops/`
- `summary.json` and `summary.tsv` in the output directory
- aggregate counts for barcode hits, useful OCR, marketplace attempts, and final action classes

### 4a. Scanner batch runner with judge stats

```bash
cd <repo-root>/scanner-api
.venv/bin/python run_batch_scan.py "../Test Photos"
```

Expected:

- one debug JSON per image under `../batch_outputs/`
- `batch_summary.json` written under `../batch_outputs/`
- summary includes `images_scanned`, `total_crops`, `judge_called`, `judge_applied`, and `unresolved_after_judge`

### 5. Bridge import path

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

### 6. Full local bridge-to-scanner smoke

Requires local HTTP bind capability.

```bash
cd <repo-root>
PYTHONPATH=. scanner-api/.venv/bin/python e2e_smoke_test.py
```

Expected:

- bridge fetches `/files/media.config`
- bridge downloads the selected image
- bridge posts handoff JSON to scanner
- scanner returns structured result

### 7. Lint

```bash
cd <repo-root>
scanner-api/.venv/bin/ruff check scanner-api bridge/llm_bridge e2e_smoke_test.py
```

Expected:

- all checks pass

### 8. Typecheck

```bash
cd <repo-root>
PYTHONPATH=. scanner-api/.venv/bin/mypy scanner-api bridge/llm_bridge
```

Expected:

- no issues found

### 9. Unit tests

```bash
cd <repo-root>
scanner-api/.venv/bin/pytest scanner-api/tests
```

Expected:

- all scanner tests pass

Focused router/judge regression slice:

```bash
cd <repo-root>
scanner-api/.venv/bin/pytest \
  scanner-api/tests/test_retrieval_router.py \
  scanner-api/tests/test_judge_affects_selection.py \
  scanner-api/tests/test_scan_core_visual_rollout.py \
  scanner-api/tests/test_run_batch_scan.py -q
```

Expected:

- helper extraction does not change router outputs
- judge-selected candidate still overrides the router candidate
- judge `unresolved` still forces unresolved crop status
- exact-barcode matches still block judge brand/model corrections

### 10. Semantic validator

```bash
cd <repo-root>
.ai/bin/validate_multi_item_crop_semantics.py .ai/proofs/multi_item_crop_proposal_scan.txt
```

Expected:

- semantically empty but JSON-valid output returns `passed=false`
- `stage_reached` explains whether the failure was Stage A, B, or C
- `missing_signals`, `blocker`, and `recommended_next_action` are non-empty on failure
