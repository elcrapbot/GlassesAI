#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
SETUP_DIR="$REPO_ROOT/.ai/setup"
OUTPUT_FILE="$SETUP_DIR/check_ai_stack_latest.md"
OPENROUTER_ENV_FILE="${OPENROUTER_ENV_FILE:-$HOME/.config/glassesai/openrouter.env}"

mkdir -p "$SETUP_DIR"

if [[ -f "$OPENROUTER_ENV_FILE" ]]; then
  # shellcheck disable=SC1090
  . "$OPENROUTER_ENV_FILE"
fi

status_line() {
  local level="$1"
  local label="$2"
  local detail="$3"
  printf '| %s | %s | %s |\n' "$level" "$label" "$detail"
}

current_dir_status() {
  if [[ "$(pwd)" == "$REPO_ROOT" ]]; then
    status_line "PASS" "current directory" "running from repo root"
  else
    status_line "WARN" "current directory" "running from $(pwd), repo root is $REPO_ROOT"
  fi
}

git_status_check() {
  if ! command -v git >/dev/null 2>&1; then
    status_line "FAIL" "git" "git command missing"
    return
  fi
  if git -C "$REPO_ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    status_line "PASS" "git" "git installed and repo is a git checkout"
  else
    status_line "WARN" "git" "git installed, but $REPO_ROOT is not an active git checkout"
  fi
}

command_status() {
  local label="$1"
  local command_name="$2"
  if command -v "$command_name" >/dev/null 2>&1; then
    status_line "PASS" "$label" "$command_name found at $(command -v "$command_name")"
  else
    status_line "FAIL" "$label" "$command_name not found"
  fi
}

gemini_status() {
  if command -v gemini >/dev/null 2>&1; then
    status_line "PASS" "gemini CLI" "gemini found at $(command -v gemini)"
    return
  fi
  if command -v antigravity >/dev/null 2>&1 && antigravity chat --help >/dev/null 2>&1; then
    status_line "PASS" "gemini CLI" "available via antigravity chat ($(command -v antigravity)); authentication/UI may still be required"
    return
  fi
  status_line "FAIL" "gemini CLI" "neither gemini nor usable antigravity chat found"
}

openrouter_status() {
  if [[ -n "${OPENROUTER_API_KEY:-}" ]]; then
    status_line "PASS" "OPENROUTER_API_KEY" "present"
  else
    status_line "WARN" "OPENROUTER_API_KEY" "missing"
  fi
}

{
  echo "# AI Stack Check"
  echo
  echo "- Generated: $(date -Iseconds)"
  echo "- Repo root: $REPO_ROOT"
  echo
  echo '| Status | Check | Detail |'
  echo '|---|---|---|'
  current_dir_status
  git_status_check
  command_status "codex CLI" "codex"
  gemini_status
  command_status "tmux" "tmux"
  command_status "jq" "jq"
  command_status "curl" "curl"
  openrouter_status
} | tee "$OUTPUT_FILE"
