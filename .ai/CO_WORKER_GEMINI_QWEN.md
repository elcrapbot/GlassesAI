# Codex + Gemini + Qwen Workflow

Codex is the builder.

## Codex Responsibilities

- implement features
- run local checks
- optionally trigger Gemini review
- optionally trigger Qwen review
- read review output files
- apply accepted fixes
- update `.ai/LAST_REVIEW_SUMMARY.md`

Qwen's standing role is defined in:

- `.ai/RIGHT_HAND_QWEN.md`

## Rules

- Never claim Gemini review happened unless a real review file was produced under `.ai/reviews/`
- Never claim Qwen review happened unless a real review file was produced under `.ai/reviews/`
- If a review tool is unavailable, record that clearly
- Keep all setup logs under `.ai/setup/`
- Keep all review artifacts under `.ai/reviews/`

## Review Order

Recommended:

1. build with Codex
2. run `.ai/bin/ai-status`
3. run `.ai/bin/ai-review`
4. inspect outputs in `.ai/reviews/`
5. apply accepted changes
6. update `.ai/LAST_REVIEW_SUMMARY.md`
