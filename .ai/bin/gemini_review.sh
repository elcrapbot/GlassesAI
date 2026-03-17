#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
PROMPT_FILE="$REPO_ROOT/.ai/prompts/gemini_review_prompt.md"
REVIEW_DIR="$REPO_ROOT/.ai/reviews"
CONTEXT_BUILDER="$REPO_ROOT/.ai/bin/build_review_context.sh"
HEADLESS_HELPER="$REPO_ROOT/.ai/bin/gemini_codeassist_review.mjs"
DEFAULT_HOME="/home/daniel"
mkdir -p "$REVIEW_DIR"

if [[ ! -d "${HOME:-}/.gemini" && -d "$DEFAULT_HOME/.gemini" ]]; then
  export HOME="$DEFAULT_HOME"
fi

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
RAW_OUTPUT_FILE="$REVIEW_DIR/gemini_review_${TIMESTAMP}.md"
REQUEST_FILE="$REVIEW_DIR/gemini_review_request_${TIMESTAMP}.md"
CONTEXT_FILE="$REVIEW_DIR/review_context_${TIMESTAMP}.md"

if [[ ! -f "$PROMPT_FILE" ]]; then
  echo "Missing prompt file: $PROMPT_FILE" | tee "$RAW_OUTPUT_FILE"
  exit 1
fi

if [[ ! -x "$CONTEXT_BUILDER" ]]; then
  echo "Missing context builder: $CONTEXT_BUILDER" | tee "$RAW_OUTPUT_FILE"
  exit 1
fi

"$CONTEXT_BUILDER" "$CONTEXT_FILE" >/dev/null

{
  cat "$PROMPT_FILE"
  echo
  cat "$CONTEXT_FILE"
} > "$REQUEST_FILE"

if command -v node >/dev/null 2>&1 && [[ -f "$HEADLESS_HELPER" ]]; then
  if node "$HEADLESS_HELPER" "$REQUEST_FILE" "$RAW_OUTPUT_FILE" > "$RAW_OUTPUT_FILE"; then
    exit 0
  fi
fi

if command -v gemini >/dev/null 2>&1; then
  gemini < "$REQUEST_FILE" | tee "$RAW_OUTPUT_FILE"
  exit 0
fi

if command -v antigravity >/dev/null 2>&1 && antigravity chat --help >/dev/null 2>&1; then
  {
    echo "# Gemini Review Not Captured"
    echo
    echo "- Timestamp: $TIMESTAMP"
    echo "- Request file: $REQUEST_FILE"
    echo "- Runtime: antigravity chat"
    echo
    echo "Antigravity is installed, but this machine does not expose a standalone headless \`gemini\` stdout CLI."
    echo
    echo "To continue manually from a desktop-capable session:"
    echo
    echo '```bash'
    printf 'antigravity chat --mode ask --reuse-window --add-file %q --add-file %q - < %q\n' "$REPO_ROOT" "$CONTEXT_FILE" "$REQUEST_FILE"
    echo '```'
    echo
    echo "No raw Gemini review text was captured automatically."
  } | tee "$RAW_OUTPUT_FILE"
  exit 1
fi

echo "Gemini runtime missing: neither gemini nor antigravity chat is available." | tee "$RAW_OUTPUT_FILE"
exit 1
