#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
SETUP_DIR="$REPO_ROOT/.ai/setup"
REPORT_FILE="$SETUP_DIR/latest_review_run.md"
mkdir -p "$SETUP_DIR"

run_step() {
  local name="$1"
  local script="$2"
  set +e
  "$script"
  local status=$?
  set -e
  if [[ $status -eq 0 ]]; then
    echo "- PASS: $name"
  else
    echo "- WARN: $name (exit $status)"
  fi
}

{
  echo "# Latest Review Run"
  echo
  echo "- Generated: $(date -Iseconds)"
  echo "- Repo root: $REPO_ROOT"
  echo
  echo "## Results"
  run_step "Gemini review" "$REPO_ROOT/.ai/bin/gemini_review.sh"
  run_step "Qwen review" "$REPO_ROOT/.ai/bin/qwen_review.sh"
  echo
  echo "## Review Directory"
  echo
  ls -1 "$REPO_ROOT/.ai/reviews" 2>/dev/null | sed 's/^/- /'
} | tee "$REPORT_FILE"
