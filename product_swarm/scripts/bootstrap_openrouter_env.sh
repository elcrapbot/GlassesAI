#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$ROOT_DIR/.env"
VENV_DIR="$ROOT_DIR/.venv"
DRY_RUN=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --env-file)
      if [[ $# -lt 2 ]]; then
        echo "[openrouter] ERROR: --env-file requires a path" >&2
        exit 2
      fi
      ENV_FILE="$2"
      shift 2
      ;;
    -h|--help)
      cat <<EOF
Usage: ./scripts/bootstrap_openrouter_env.sh [--dry-run] [--env-file PATH]

Checks OpenRouter-related environment configuration for product_swarm.
EOF
      exit 0
      ;;
    *)
      echo "[openrouter] ERROR: unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

log() {
  echo "[openrouter] $*"
}

warn() {
  echo "[openrouter] WARNING: $*" >&2
}

require_env_file() {
  if [[ -f "$ENV_FILE" ]]; then
    return 0
  fi
  echo "[openrouter] ERROR: missing .env at $ENV_FILE" >&2
  echo "[openrouter] Run ./scripts/bootstrap.sh first or pass --env-file PATH." >&2
  exit 1
}

check_venv() {
  if [[ -x "$VENV_DIR/bin/python" ]]; then
    log "venv found: $VENV_DIR"
  else
    warn "missing venv at $VENV_DIR"
    warn "Run ./scripts/bootstrap.sh before relying on this environment."
  fi
}

load_env() {
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
}

print_model_summary() {
  log "model routing summary:"
  for key in ORCHESTRATOR EVIDENCE QUERY FUSION NAV_REVIEW CODE_PATCH CODE_REVIEW; do
    model_var="${key}_MODEL"
    sort_var="${key}_PROVIDER_SORT"
    fallback_var="${key}_FALLBACK_MODELS"
    echo "  - $key: model=${!model_var:-unset} sort=${!sort_var:-unset} fallbacks=${!fallback_var:-}"
  done
}

print_budget_summary() {
  local job_budget="${MAX_LLM_CALLS_PER_JOB:-24}"
  local crop_budget="${MAX_LLM_CALLS_PER_CROP:-4}"
  local page_budget="${MAX_REVIEW_CALLS_PER_PAGE:-2}"
  log "budget summary: job=$job_budget crop=$crop_budget page_review=$page_budget"
  if [[ "$job_budget" -lt 12 ]]; then
    warn "MAX_LLM_CALLS_PER_JOB looks low for multi-engine review workloads"
  fi
}

print_policy_summary() {
  log "dry-run policy:"
  echo "  - orchestrator/evidence/query/fusion prefer local heuristics first, then OpenRouter"
  echo "  - nav review uses Mistral Small 3.1 free first, then OpenRouter fallback, then local heuristics"
  echo "  - code patch/review reserve Qwen coder free models for maintenance tasks only"
}

require_env_file
check_venv
log "env file: $ENV_FILE"
if [[ "$DRY_RUN" -eq 1 ]]; then
  log "dry run enabled"
fi
load_env

log "ENABLE_OPENROUTER=${ENABLE_OPENROUTER:-unset}"
if [[ -z "${OPENROUTER_API_KEY:-}" ]]; then
  warn "OPENROUTER_API_KEY is empty"
else
  log "OPENROUTER_API_KEY is present"
fi

print_model_summary
print_budget_summary
print_policy_summary
