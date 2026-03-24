#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
PROMPT_FILE="$REPO_ROOT/.ai/prompts/gemini_review_prompt.md"
REVIEW_DIR="$REPO_ROOT/.ai/reviews"
CONTEXT_BUILDER="$REPO_ROOT/.ai/bin/build_review_context.sh"
LAST_REVIEW_SUMMARY="$REPO_ROOT/.ai/LAST_REVIEW_SUMMARY.md"
DEFAULT_HOME="/home/daniel"
OPENROUTER_ENV_FILE="${OPENROUTER_ENV_FILE:-$HOME/.config/glassesai/openrouter.env}"
mkdir -p "$REVIEW_DIR"

if [[ ! -f "$OPENROUTER_ENV_FILE" && -f "$DEFAULT_HOME/.config/glassesai/openrouter.env" ]]; then
  export HOME="$DEFAULT_HOME"
  OPENROUTER_ENV_FILE="$HOME/.config/glassesai/openrouter.env"
fi

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
MODEL="${1:-${OPENROUTER_MODEL:-qwen/qwen-2.5-coder-32b-instruct:free}}"
FALLBACK_MODELS_CSV="${OPENROUTER_FALLBACK_MODELS:-openrouter/free}"
RAW_OUTPUT_FILE="$REVIEW_DIR/qwen_review_${TIMESTAMP}.json"
TEXT_OUTPUT_FILE="$REVIEW_DIR/qwen_review_${TIMESTAMP}.md"
CONTEXT_FILE="$REVIEW_DIR/review_context_${TIMESTAMP}.md"

if [[ -f "$OPENROUTER_ENV_FILE" ]]; then
  # shellcheck disable=SC1090
  . "$OPENROUTER_ENV_FILE"
fi

if ! command -v curl >/dev/null 2>&1; then
  echo "curl is missing. Suggested install: apt install curl" | tee "$TEXT_OUTPUT_FILE"
  exit 1
fi

if ! command -v jq >/dev/null 2>&1; then
  echo "jq is missing. Suggested install: apt install jq" | tee "$TEXT_OUTPUT_FILE"
  exit 1
fi

if [[ -z "${OPENROUTER_API_KEY:-}" ]]; then
  echo "OPENROUTER_API_KEY is missing." | tee "$TEXT_OUTPUT_FILE"
  exit 1
fi

if [[ "$MODEL" != *:free ]]; then
  echo "Refusing non-free model: $MODEL" | tee "$TEXT_OUTPUT_FILE"
  echo "Set OPENROUTER_MODEL to a free model id ending in :free, or pass one as the first argument." | tee -a "$TEXT_OUTPUT_FILE"
  exit 1
fi

if [[ ! -f "$PROMPT_FILE" ]]; then
  echo "Missing prompt file: $PROMPT_FILE" | tee "$TEXT_OUTPUT_FILE"
  exit 1
fi

if [[ ! -x "$CONTEXT_BUILDER" ]]; then
  echo "Missing context builder: $CONTEXT_BUILDER" | tee "$TEXT_OUTPUT_FILE"
  exit 1
fi

"$CONTEXT_BUILDER" "$CONTEXT_FILE" >/dev/null

changed_files="$(
  {
    git -C "$REPO_ROOT" diff --name-only
    git -C "$REPO_ROOT" diff --cached --name-only
    git -C "$REPO_ROOT" ls-files --others --exclude-standard
  } 2>/dev/null | awk 'NF && !seen[$0]++'
)"

PROMPT_TEXT="$(
  cat "$PROMPT_FILE"
  printf '\n\n'
  cat <<'EOF'
Qwen-specific review requirements:

- Review the changed files first and treat them as the primary scope.
- Do not return generic architecture advice unless it is directly caused by the changed code.
- Name the concrete changed files you reviewed.
- If the review output says "Gemini Review Findings" or fails to mention the changed files, the review is low-signal and failed.
- If there are no findings, say "no findings" and then list residual risks and untested paths.

Required output sections:

1. Files reviewed
2. Commands run
3. Findings
4. Residual risks or untested paths
EOF
  printf '\n\n'
  cat "$CONTEXT_FILE"
)"
PROMPT_TEXT_FILE="$(mktemp)"
printf '%s' "$PROMPT_TEXT" > "$PROMPT_TEXT_FILE"
trap 'rm -f "$PROMPT_TEXT_FILE"' EXIT

review_quality() {
  local text_file="$1"
  if grep -q 'Gemini Review Findings' "$text_file"; then
    echo "low_signal|wrong_reviewer_label"
    return
  fi

  if [[ -z "$changed_files" ]]; then
    echo "grounded|no_changed_files"
    return
  fi

  while IFS= read -r path; do
    [[ -z "$path" ]] && continue
    base="$(basename "$path")"
    if grep -Fq "$path" "$text_file" || grep -Fq "$base" "$text_file"; then
      echo "grounded|mentions_changed_file"
      return
    fi
  done <<< "$changed_files"

  echo "low_signal|does_not_reference_changed_files"
}

write_last_review_summary() {
  local selected_model="$1"
  local text_output_file="$2"
  local quality_info quality reason
  quality_info="$(review_quality "$text_output_file")"
  quality="${quality_info%%|*}"
  reason="${quality_info#*|}"

  {
    echo "# Last Review Summary"
    echo
    echo "- Status: completed"
    echo "- Last reviewer: qwen"
    echo "- Review timestamp: $(date '+%Y-%m-%d %H:%M:%S %Z')"
    echo "- Review artifact: \`${TEXT_OUTPUT_FILE#$REPO_ROOT/}\`"
    echo "- Review context: \`${CONTEXT_FILE#$REPO_ROOT/}\`"
    echo "- Model used: \`$selected_model\`"
    echo "- Review quality: $quality"
    echo "- Review quality reason: $reason"
    if [[ -n "$changed_files" ]]; then
      echo "- Reviewed files:"
      while IFS= read -r path; do
        [[ -z "$path" ]] && continue
        echo "  - \`$path\`"
      done <<< "$changed_files"
    else
      echo "- Reviewed files: none detected from git state"
    fi
  } > "$LAST_REVIEW_SUMMARY"
}

build_payload() {
  local selected_model="$1"
  jq -n \
    --arg model "$selected_model" \
    --rawfile prompt "$PROMPT_TEXT_FILE" \
    '{
      model: $model,
      messages: [
        {
          role: "user",
          content: $prompt
        }
      ]
    }'
}

run_request() {
  local selected_model="$1"
  local response_file="$2"
  build_payload "$selected_model" \
    | curl -sS https://openrouter.ai/api/v1/chat/completions \
        -H "Authorization: Bearer ${OPENROUTER_API_KEY}" \
        -H "Content-Type: application/json" \
        -d @- \
        > "$response_file"
}

models_to_try=("$MODEL")
IFS=',' read -r -a fallback_models <<< "$FALLBACK_MODELS_CSV"
for fallback_model in "${fallback_models[@]}"; do
  trimmed="$(printf '%s' "$fallback_model" | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')"
  [[ -z "$trimmed" ]] && continue
  if [[ "$trimmed" != "openrouter/free" && "$trimmed" != *:free ]]; then
    echo "Skipping non-free fallback model: $trimmed" >> "$TEXT_OUTPUT_FILE"
    continue
  fi
  if [[ "$trimmed" != "$MODEL" ]]; then
    models_to_try+=("$trimmed")
  fi
done

tmp_response="$(mktemp)"
selected_model=""
for candidate_model in "${models_to_try[@]}"; do
  run_request "$candidate_model" "$tmp_response"
  if jq -e '.choices[0].message.content' "$tmp_response" >/dev/null 2>&1; then
    selected_model="$candidate_model"
    break
  fi
done

if [[ -z "$selected_model" ]]; then
  mv "$tmp_response" "$RAW_OUTPUT_FILE"
  {
    echo "No successful OpenRouter review response."
    echo
    echo "Tried models:"
    for candidate_model in "${models_to_try[@]}"; do
      echo "- $candidate_model"
    done
  } | tee "$TEXT_OUTPUT_FILE"
  exit 1
fi

mv "$tmp_response" "$RAW_OUTPUT_FILE"
{
  echo "Model used: $selected_model"
  echo
  jq -r '.choices[0].message.content // "No review content returned."' "$RAW_OUTPUT_FILE"
} | tee "$TEXT_OUTPUT_FILE"

write_last_review_summary "$selected_model" "$TEXT_OUTPUT_FILE"
