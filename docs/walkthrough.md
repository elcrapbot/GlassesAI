# Walkthrough

## Goal

Walk the project from the first independent test through the current integrated bridge-to-scanner path.

## Step 1: Verify Scanner Runtime

Run:

```bash
cd <repo-root>/scanner-api
.venv/bin/python smoke_test.py
```

This confirms the scanner imports, optional dependencies, and preprocessing path are alive.

## Step 2: Verify Local Scanner Input

Run:

```bash
cd <repo-root>/scanner-api
.venv/bin/python scan_file.py \
  "../Test Photos/IMG_3810.jpg" \
  --dump-crops ./debug-crops
```

This confirms local image decode, crop proposal, barcode decode attempts, and structured scanner output.

## Step 3: Verify Handoff Contract

Run:

```bash
cd <repo-root>/scanner-api
.venv/bin/python handoff_smoke_test.py
```

This confirms the bridge-facing `POST /scan-handoff` contract.

## Step 4: Verify Bridge Imports

Run:

```bash
cd <repo-root>
PYTHONPATH=bridge python3 - <<'PY'
import llm_bridge
from llm_bridge import bigdata_protocol, media_fetch, scanner_client, transfer_mode
print('imports_ok', bool(llm_bridge), bool(bigdata_protocol), bool(media_fetch), bool(scanner_client), bool(transfer_mode))
PY
```

This confirms the bridge package is importable and its modules are wired.

## Step 5: Verify Local End-To-End Path

Run:

```bash
cd <repo-root>
PYTHONPATH=. scanner-api/.venv/bin/python e2e_smoke_test.py
```

This fixture-based path proves:

- media listing fetch
- image download
- scanner handoff submission
- structured scanner response

## Step 6: Verify Hygiene

Run:

```bash
cd <repo-root>
scanner-api/.venv/bin/ruff check scanner-api bridge/llm_bridge
```

Then:

```bash
cd <repo-root>
PYTHONPATH=. scanner-api/.venv/bin/mypy scanner-api bridge/llm_bridge
```

## Current Interpretation

If steps 1 through 6 pass, the working system conclusion is:

- bridge and scanner plumbing are stable
- the main remaining problem is scanner quality on real imagery
- the next engineering wins are better fixtures, better lookup, and better crop ranking
