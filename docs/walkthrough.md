# Walkthrough

## Goal

Walk the project from the first independent test through the current integrated bridge-to-scanner path.

## Step 1: Verify Scanner Runtime

Run:

```bash
/home/daniel/GlassesAI/scanner-api/.venv/bin/python \
  /home/daniel/GlassesAI/scanner-api/smoke_test.py
```

This confirms the scanner imports, optional dependencies, and preprocessing path are alive.

## Step 2: Verify Local Scanner Input

Run:

```bash
/home/daniel/GlassesAI/scanner-api/.venv/bin/python \
  /home/daniel/GlassesAI/scanner-api/scan_file.py \
  /home/daniel/Downloads/IMG_3754.JPG \
  --dump-crops /home/daniel/GlassesAI/scanner-api/debug-crops
```

This confirms local image decode, crop proposal, barcode decode attempts, and structured scanner output.

## Step 3: Verify Handoff Contract

Run:

```bash
/home/daniel/GlassesAI/scanner-api/.venv/bin/python \
  /home/daniel/GlassesAI/scanner-api/handoff_smoke_test.py
```

This confirms the bridge-facing `POST /scan-handoff` contract.

## Step 4: Verify Bridge Imports

Run:

```bash
PYTHONPATH=/home/daniel/GlassesAI/bridge python3 - <<'PY'
import llm_bridge
from llm_bridge import bigdata_protocol, media_fetch, scanner_client, transfer_mode
print('imports_ok', bool(llm_bridge), bool(bigdata_protocol), bool(media_fetch), bool(scanner_client), bool(transfer_mode))
PY
```

This confirms the bridge package is importable and its modules are wired.

## Step 5: Verify Local End-To-End Path

Run:

```bash
PYTHONPATH=/home/daniel/GlassesAI \
  /home/daniel/GlassesAI/scanner-api/.venv/bin/python \
  /home/daniel/GlassesAI/e2e_smoke_test.py
```

This fixture-based path proves:

- media listing fetch
- image download
- scanner handoff submission
- structured scanner response

## Step 6: Verify Hygiene

Run:

```bash
/home/daniel/GlassesAI/scanner-api/.venv/bin/ruff check \
  /home/daniel/GlassesAI/scanner-api \
  /home/daniel/GlassesAI/bridge/llm_bridge
```

Then:

```bash
PYTHONPATH=/home/daniel/GlassesAI \
  /home/daniel/GlassesAI/scanner-api/.venv/bin/mypy \
  /home/daniel/GlassesAI/scanner-api \
  /home/daniel/GlassesAI/bridge/llm_bridge
```

## Current Interpretation

If steps 1 through 6 pass, the working system conclusion is:

- bridge and scanner plumbing are stable
- the main remaining problem is scanner quality on real imagery
- the next engineering wins are better fixtures, better lookup, and better crop ranking
