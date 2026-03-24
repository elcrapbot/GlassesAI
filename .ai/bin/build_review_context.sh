#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 OUTPUT_FILE" >&2
  exit 1
fi

OUTPUT_FILE="$1"
mkdir -p "$(dirname "$OUTPUT_FILE")"

key_files=(
  "README.md"
  "TODO.md"
  ".ai/PROJECT.md"
  ".ai/CURRENT_STATE.md"
  ".ai/DECISIONS.md"
  ".ai/LAST_REVIEW_SUMMARY.md"
  "docs/system_architecture.md"
  "docs/implementation.md"
  "docs/workinprocess.md"
  "docs/scanner_contract.md"
  "scanner-api/main.py"
  "scanner-api/scan_core.py"
  "scanner-api/detector.py"
  "scanner-api/barcode.py"
  "scanner-api/lookup_engine.py"
  "scanner-api/decision.py"
  "bridge/README.md"
  "bridge/llm_bridge/scanner_client.py"
  "bridge/llm_bridge/bigdata_protocol.py"
  "bridge/llm_bridge/media_fetch.py"
  "bridge/llm_bridge/transfer_mode.py"
)

changed_files() {
  if ! git -C "$REPO_ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    return
  fi

  {
    git -C "$REPO_ROOT" diff --name-only
    git -C "$REPO_ROOT" diff --cached --name-only
    git -C "$REPO_ROOT" ls-files --others --exclude-standard
  } | awk 'NF && !seen[$0]++'
}

git_summary() {
  if git -C "$REPO_ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    git -C "$REPO_ROOT" status --short
    printf '\n'
    git -C "$REPO_ROOT" diff --stat
  else
    printf 'Git checkout unavailable in %s. Using filesystem-based review context.\n' "$REPO_ROOT"
  fi
}

directory_summary() {
  find "$REPO_ROOT" \
    \( -path "$REPO_ROOT/scanner-api/.venv" -o -path "$REPO_ROOT/.ruff_cache" -o -path "$REPO_ROOT/__pycache__" -o -path "$REPO_ROOT/scanner-api/__pycache__" -o -path "$REPO_ROOT/bridge/__pycache__" \) -prune \
    -o -maxdepth 3 -type f -print \
    | sed "s#^$REPO_ROOT/##" \
    | sort
}

{
  echo "# Review Context"
  echo
  echo "- Generated: $(date -Iseconds)"
  echo "- Repo root: $REPO_ROOT"
  echo
  echo "## Repository Summary"
  echo
  echo "This project has two main code lanes:"
  echo
  echo "- \`scanner-api/\`: image scanning and decision service"
  echo "- \`bridge/llm_bridge/\`: glasses media import and scanner handoff"
  echo
  echo "## Git Or Filesystem Status"
  echo
  echo '```text'
  git_summary
  echo '```'
  echo
  echo "## Directory Summary"
  echo
  echo '```text'
  directory_summary
  echo '```'
  echo
  echo "## Key File Contents"
  echo

  for relative_path in "${key_files[@]}"; do
    absolute_path="$REPO_ROOT/$relative_path"
    if [[ ! -f "$absolute_path" ]]; then
      continue
    fi
    echo "### $relative_path"
    echo
    echo '```'
    sed -n '1,220p' "$absolute_path"
    echo '```'
    echo
  done

  changed_list="$(changed_files || true)"
  if [[ -n "$changed_list" ]]; then
    echo "## Changed Files To Review First"
    echo
    echo '```text'
    printf '%s\n' "$changed_list"
    echo '```'
    echo

    while IFS= read -r relative_path; do
      [[ -z "$relative_path" ]] && continue
      absolute_path="$REPO_ROOT/$relative_path"
      echo "### Changed: $relative_path"
      echo
      if git -C "$REPO_ROOT" ls-files --error-unmatch "$relative_path" >/dev/null 2>&1; then
        echo "#### Diff"
        echo
        echo '```diff'
        git -C "$REPO_ROOT" diff -- "$relative_path" || true
        git -C "$REPO_ROOT" diff --cached -- "$relative_path" || true
        echo '```'
        echo
      else
        echo "_Untracked file_"
        echo
      fi
      if [[ -f "$absolute_path" ]]; then
        echo "#### Current Contents"
        echo
        echo '```'
        sed -n '1,260p' "$absolute_path"
        echo '```'
        echo
      fi
    done <<< "$changed_list"
  fi
} > "$OUTPUT_FILE"

printf '%s\n' "$OUTPUT_FILE"
