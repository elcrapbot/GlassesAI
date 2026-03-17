# Current State

- Primary active task: make Gemini and Qwen fully controllable for repository audits from this machine
- Status: completed for the review workflow and verified with fresh live review outputs
- Gemini path no longer relies on the interactive `gemini` CLI for audits
- Qwen path uses OpenRouter via local wrapper script

## What Changed

- Added headless Gemini review helper: `.ai/bin/gemini_codeassist_review.mjs`
- Updated `.ai/bin/gemini_review.sh` to use the headless helper first
- Updated `.ai/bin/gemini_review.sh` and `.ai/bin/qwen_review.sh` to fall back to `/home/daniel` when `HOME` is wrong in another shell/session
- Created local Gemini OAuth cache for the review helper at `/home/daniel/.config/glassesai/gemini_oauth.json`
- Added optional per-crop retailer search in `scanner-api` using Google Custom Search image queries for Amazon, Walmart, and Costco
- Search fan-out is bounded by detected crop count, and empty/no-match search responses are non-fatal
- Added lookup/search confidence handling in `scanner-api`
- Any lookup or retailer-search candidate with confidence `>= 0.60` is now surfaced in crop-level `analysis_candidates` and top-level `further_analysis`
- Ran a targeted Gemini architecture review of the new multi-item lookup route
- Gemini verdict: current route is a safe stopgap but not the right long-term path; search should become a first-class candidate generator inside one unified scoring pipeline
- Added multimodal Gemini helper: `.ai/bin/gemini_codeassist_multimodal_review.mjs`
- Ran a real-photo feasibility review against `Test Photos/IMG_3810.jpg`
- Attempted a Gemini `3.1` model identifier first; `gemini-3.1-pro` was rejected as not found in this runtime
- Completed the image-based review with `gemini-2.5-pro` and saved the response
- Added normalized pricing fields in `scanner-api` candidates:
  - `current_price`
  - `regular_price`
  - `sale_price`
  - `price_type`
  - promo flags for `member_only`, `coupon_required`, and `promo_active`
- Effective price selection now prefers a clearly active sale price, but preserves conditional sale prices as metadata instead of treating them as the real price automatically
- Added shared-state helper commands:
  - `.ai/bin/ai-status`
  - `.ai/bin/ai-log`
  - `.ai/bin/ai-heartbeat`
  - `.ai/bin/ai-watchdog`
- Added persistent markdown state files for cross-session coordination:
  - `.ai/WORK_LOG.md`
  - `.ai/HEARTBEAT.md`
  - `.ai/EXECUTION_BOARD.md`
  - `.ai/WATCHDOG.md`
- Added current-state architecture and board docs:
  - `docs/revised_architecture_2026-03-16.md`
  - `.ai/BIG_BOARD.md`
  - `.ai/MAGIC_HOUR.md`
  - `.ai/BIG_BOARD_STATE.tsv`
  - `.ai/BOARD_CHANGE_LOG.md`
  - `.ai/DAILY_AGENT_LOG.md`
  - `.ai/PEER_REVIEW_LOG.md`
  - `.ai/initiative.md`
  - `.ai/supervisor_initiative.md`
  - `.ai/SUPERVISOR_STATUS.md`
  - `.ai/APPROVALS.md`

## Latest Verification

- Gemini live review output: `.ai/reviews/gemini_review_20260316_181613.md`
- Qwen live review output: `.ai/reviews/qwen_review_20260316_181408.md`
- Scanner smoke test passed in `scanner-api/.venv`
- Gemini image feasibility review: `.ai/reviews/gemini_photo_route_feasibility_20260316_response.md`
- `python3 -m py_compile` passed for the updated scanner pricing files

## Current Meaning

- For audit/review runs, both Gemini and Qwen are now script-controlled
- The standalone `gemini` CLI may still try browser auth if invoked directly, but the project review path is not blocked by that anymore
- Gemini inspected a real product photo and recommended a cascading hybrid route:
  - parse high-value identifiers first
  - run targeted lookups before broad text/image search
  - only use unified scoring on the weaker fallback candidates

## Session Logging Rule

- When a working session has used roughly another 25 percent of its context window, update shared on-disk state before continuing too far
- Minimum update target: `.ai/CURRENT_STATE.md`
- If the work is date-specific or plan-specific, also update the relevant file in `.ai/setup/`
- Apply this rule consistently for:
  - Codex
  - Qwen review/audit runs
  - Gemini review/audit runs
- The purpose is to make parallel or resumed sessions able to answer:
  - what we are doing
  - what changed
  - what the next step is
- Operational helper commands:
  - run `.ai/bin/ai-status` before starting work in a new session
  - use `.ai/bin/ai-log` for append-only notes
  - use `.ai/bin/ai-heartbeat once` or `.ai/bin/ai-heartbeat watch` for periodic markdown check-ins
  - run `.ai/bin/ai-watchdog` to see whether the active session is on schedule or at risk
  - read `.ai/BIG_BOARD.md` for the last-heartbeat red/yellow/green board across Codex, Gemini, and Qwen
  - use `.ai/bin/ai-magic-hour` for the daily audit/test/review window
  - use `.ai/bin/ai-board-update` to change board status with enforced downgrade/upgrade rules
  - use `.ai/bin/ai-next-task` to pick the next red/yellow task or declare magic hour if none remain
  - use `.ai/bin/ai-work-note` to record what an AI changed today and the board color before/after
  - use `.ai/bin/ai-peer-review-note` to record how another AI judged that work
  - use `.ai/bin/ai-what-is-codex-doing`, `.ai/bin/ai-what-is-gemini-doing`, and `.ai/bin/ai-what-is-qwen-doing` for phone-friendly activity checks
  - read `.ai/initiative.md` for Gemini/Qwen independent-action trigger rules
  - read `.ai/supervisor_initiative.md` for Codex supervisory trigger and stabilization rules
  - the `systemd --user` timer `ai-supervisor.timer` now runs `.ai/bin/ai-supervisor` every 15 minutes
  - use `.ai/bin/ai-dashboard` for a short phone-friendly summary
  - use `.ai/bin/ai-codex-start` if you want a fresh Codex shell to read shared state before you talk to it
  - read `.ai/APPROVALS.md` before approving persisted permissions from a remote phone session

## Next Likely Work

- Implement the high-value identifier extraction and targeted lookup stage Gemini recommended for the real-photo flow
- Then verify the partially refactored unified candidate pipeline still compiles and passes scanner smoke tests
- Keep this file updated whenever the active objective changes so other sessions can read the handoff state
