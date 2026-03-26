#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="$ROOT_DIR/.venv"
PYTHON_BIN="${PYTHON_BIN:-python3}"
DRY_RUN=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      cat <<EOF
Usage: ./scripts/bootstrap.sh [--dry-run]

Bootstraps the local product_swarm environment.

Options:
  --dry-run   Print the actions without installing or modifying files.
EOF
      exit 0
      ;;
    *)
      echo "[bootstrap] ERROR: unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

run_cmd() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[bootstrap] DRY RUN:'
    for arg in "$@"; do
      printf ' %q' "$arg"
    done
    printf '\n'
    return 0
  fi
  "$@"
}

ensure_writable_dir() {
  local dir="$1"
  run_cmd mkdir -p "$dir"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[bootstrap] DRY RUN: writable check skipped for $dir"
    return 0
  fi
  local probe="$dir/.bootstrap_write_test"
  : > "$probe" || {
    echo "[bootstrap] ERROR: cannot write to $dir" >&2
    echo "[bootstrap] Fix permissions or choose a writable OUTPUT_DIR before running again." >&2
    exit 1
  }
  rm -f "$probe"
}

check_python() {
  echo "[bootstrap] root: $ROOT_DIR"
  if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
    echo "[bootstrap] ERROR: python binary not found: $PYTHON_BIN" >&2
    echo "[bootstrap] Set PYTHON_BIN or install Python 3.11+." >&2
    exit 1
  fi
  "$PYTHON_BIN" - <<'PY'
import sys
if sys.version_info < (3, 11):
    raise SystemExit("Python 3.11+ is required")
print(f"[bootstrap] python ok: {sys.version.split()[0]}")
PY
}

ensure_venv() {
  if [[ -x "$VENV_DIR/bin/python" ]]; then
    echo "[bootstrap] venv already exists: $VENV_DIR"
    return 0
  fi
  echo "[bootstrap] creating venv at $VENV_DIR"
  run_cmd "$PYTHON_BIN" -m venv "$VENV_DIR"
}

ensure_requirements() {
  if [[ ! -x "$VENV_DIR/bin/python" ]]; then
    echo "[bootstrap] ERROR: missing venv python at $VENV_DIR/bin/python" >&2
    echo "[bootstrap] Re-run bootstrap after fixing Python or venv creation." >&2
    exit 1
  fi
  echo "[bootstrap] installing requirements from $ROOT_DIR/requirements.txt"
  if ! run_cmd "$VENV_DIR/bin/pip" install -r "$ROOT_DIR/requirements.txt"; then
    echo "[bootstrap] ERROR: failed to install Python requirements" >&2
    echo "[bootstrap] Check network access, package index access, or rerun after activating the venv manually." >&2
    exit 1
  fi
}

playwright_browser_present() {
  if [[ ! -x "$VENV_DIR/bin/python" ]]; then
    return 1
  fi
  "$VENV_DIR/bin/python" - <<'PY' >/dev/null 2>&1
from pathlib import Path
try:
    from playwright.sync_api import sync_playwright
except Exception:
    raise SystemExit(1)
with sync_playwright() as playwright:
    path = Path(playwright.chromium.executable_path)
    raise SystemExit(0 if path.exists() else 1)
PY
}

ensure_playwright_browser() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "[bootstrap] DRY RUN: would verify Playwright Chromium and install if missing"
  return 0
fi
  if playwright_browser_present; then
    echo "[bootstrap] playwright chromium already present"
    return 0
  fi
  echo "[bootstrap] installing playwright chromium browser"
  if ! run_cmd "$VENV_DIR/bin/python" -m playwright install chromium; then
    echo "[bootstrap] ERROR: failed to install Playwright Chromium" >&2
    echo "[bootstrap] Check network access, browser cache permissions, or rerun: $VENV_DIR/bin/python -m playwright install chromium" >&2
    exit 1
  fi
}

ensure_env_file() {
  if [[ -f "$ROOT_DIR/.env" ]]; then
    echo "[bootstrap] .env already exists"
    return 0
  fi
  if [[ ! -f "$ROOT_DIR/.env.example" ]]; then
    echo "[bootstrap] ERROR: missing .env.example at $ROOT_DIR/.env.example" >&2
    exit 1
  fi
  echo "[bootstrap] creating .env from .env.example"
  run_cmd cp "$ROOT_DIR/.env.example" "$ROOT_DIR/.env"
}

check_tesseract() {
  if command -v tesseract >/dev/null 2>&1; then
    echo "[bootstrap] tesseract found: $(tesseract --version | head -n 1)"
    return 0
  fi
  echo "[bootstrap] WARNING: tesseract is not installed"
  echo "[bootstrap] OCR will degrade until you install it:"
  echo "sudo apt-get update && sudo apt-get install -y tesseract-ocr"
}

print_next_commands() {
  echo
  echo "[bootstrap] next commands:"
  echo "cd $ROOT_DIR"
  echo ". .venv/bin/activate"
  echo "PYTHONPATH=. python -m app.main --image /path/to/image.jpg"
  echo "PYTHONPATH=. python -m app.main --image /path/to/image.jpg --use-langgraph"
  echo "ls data/<job_id>/review_packets"
  echo "ls data/<job_id>/state_summary.json data/<job_id>/state_resume.json"
  echo "./scripts/bootstrap_openrouter_env.sh --dry-run"
}

check_python
ensure_venv
ensure_requirements
ensure_playwright_browser
ensure_writable_dir "$ROOT_DIR/data"
ensure_writable_dir "$(dirname "$ROOT_DIR/data/langgraph_checkpoints.db")"
ensure_env_file
check_tesseract
print_next_commands
