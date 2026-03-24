# Current State

- Primary active task: drive RED/YELLOW work by explicit outcome contracts instead of activity-only liveness
- Status: outcome ledger, explicit assignment, and proof-task validation are now wired into the repo-side AI control plane
- Gemini path no longer relies on the interactive `gemini` CLI for audits
- Qwen path uses OpenRouter via local wrapper script

## What Changed

- Fixed the repo-side AI liveness path so `ai-supervisor` maintains per-session heartbeat sidecars under ignored `.ai/heartbeats/`
- Added `.ai/bin/ai-worker-status` to classify managed tmux workers as `active`, `idle`, `stuck`, or `dead`
- Updated `.ai/bin/ai-control-status`, `.ai/bin/ai-watchdog`, `.ai/bin/ai-dashboard`, and `.ai/bin/ai-status` to surface worker liveness details and recovery state
- Added safe self-healing in `.ai/bin/ai-supervisor`:
  - ensure a `heartbeat` tmux window exists for each managed session
  - restart stale/missing heartbeat sidecars automatically
  - restart dead sessions
  - only restart a stuck worker session when it is unattached and past the longer stuck-restart threshold
- Added recovery validation gating:
  - when any worker transitions from `dead` or `stuck` to `active` or `idle`, the supervisor now runs `ai-status`
  - then runs `ai-dashboard`
  - then rerenders/verifies the board state
  - only after that verification can control status return to `on_track`
- Added structured task outcome ledger: `.ai/TASK_OUTCOMES.tsv`
- Added task helpers:
  - `.ai/bin/ai-task-status`
  - `.ai/bin/ai-task-update`
  - `.ai/bin/ai-task-validate`
- Added staged semantic validation for the multi-item crop proposal proof path:
  - `.ai/bin/validate_multi_item_crop_semantics.py`
  - Stage A requires at least one crop plus one useful OCR/barcode identifier
  - Stage B requires at least one candidate match or an explicit non-unknown retrieval failure reason
  - Stage C requires an evidence-backed Buy/Possible/Skip-compatible decision; generic empty `Skip` no longer passes
- Extended task outcome tracking with semantic fields:
  - `stage_reached`
  - `missing_signals`
  - `recommended_next_action`
- Updated `ai-task-validate`, `ai-control-status`, `ai-dashboard`, `ai-status`, `ai-watchdog`, and `ai-board-render` to surface semantic stage, missing signals, blocker, and recommended next action in the existing outcome flow
- `ai-next-task` now carries the active task's definition of done, next action, worker, artifact, validation, and progress fields
- `ai-control-status`, `ai-watchdog`, `ai-dashboard`, `ai-status`, and `ai-board-render` now surface task outcome fields instead of only color plus liveness
- `ai-supervisor` now:
  - ensures every active RED/YELLOW task has a next action and assigned worker
  - sends explicit worker assignments instead of vague nudges when safe
  - records expected artifacts
  - runs task validation via `ai-task-validate`
  - keeps tasks YELLOW/RED until evidence exists, instead of treating visible activity as sufficient
- `ai-work-note`, `ai-peer-review-note`, and `ai-review-gap` now carry task/workstream artifact context so reviews can be linked to concrete work
- Added `.ai/heartbeats/` to `.gitignore` so per-session runtime heartbeat files are not tracked
- Added headless Gemini review helper: `.ai/bin/gemini_codeassist_review.mjs`
- Updated `.ai/bin/gemini_review.sh` to use the headless helper first
- Updated `.ai/bin/gemini_review.sh` and `.ai/bin/qwen_review.sh` to fall back to `$HOME` when `HOME` is wrong in another shell/session
- Created a local Gemini OAuth cache for the review helper under `$HOME/.config/glassesai/`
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

- `bash .ai/bin/ai-supervisor` created live `heartbeat` tmux windows for `codex`, `gemini`, `qwen`, and `ops`
- Live worker status verification shows 4 fresh worker heartbeats, 0 dead workers, and 0 stuck workers
- `.ai/bin/ai-control-status` now includes explicit recovery verification state in addition to heartbeat, board-sync, and review-gap checks
- Targeted Qwen runtime diagnosis saved at `.ai/reviews/qwen_liveness_runtime_review_20260318_150435.md`
- Qwen verdict on the runtime evidence: the original liveness bug appears fixed
- Gemini live review output: `.ai/reviews/gemini_review_20260316_181613.md`
- Qwen live review output: `.ai/reviews/qwen_review_20260316_181408.md`
- Scanner smoke test passed in `scanner-api/.venv`
- Gemini image feasibility review: `.ai/reviews/gemini_photo_route_feasibility_20260316_response.md`
- `python3 -m py_compile` passed for the updated scanner pricing files
- Live proof case:
  - task: `Multi-item crop proposal`
  - assigned worker: `ops`
  - artifact: `.ai/proofs/multi_item_crop_proposal_scan.txt`
  - validation artifact: `.ai/validation/multi_item_crop_proposal_latest.txt`
  - result: proof path was recovered from a stale `structural_invalid` state and now returns parseable JSON again
  - current runtime guard: EasyOCR is disabled by default because it was crashing the scan process in this environment
  - current proof result: semantic validation passes at `stage_c_evidence_backed_decision_passed`
  - current evidence: one barcode-backed `possible` decision plus explicit retrieval blockers where candidate retrieval is unavailable
  - current status: task remains `YELLOW`; the proof route is alive again, but crop quality, dedup, and stronger non-barcode identification still need work

## Current Meaning

- For audit/review runs, both Gemini and Qwen are script-controlled
- The standalone `gemini` CLI may still try browser auth if invoked directly, but the project review path is not blocked by that anymore
- The remaining supervision risk is not liveness but task quality: many YELLOW/RED workstreams still need better next actions, review linkage, and real completion evidence
- Shared operating expectation for all agents:
  - act like a critical business partner with initiative
  - prioritize quality and speed
  - avoid sycophantic, low-signal agreement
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

## Daily Git Hygiene

- Every active coding day must start with `git fetch origin` and a check of `git status --short --branch`
- Before changing code, confirm the current branch and whether local work is ahead or behind `origin/main`
- Commit meaningful work in small units with messages that describe the actual change, not a vague checkpoint
- Do not leave secret-bearing values in tracked files; prefer local config under `$HOME/.config/` or environment variables
- Before any push, scan recent changes for tokens, client secrets, API keys, or machine-local credential paths
- Treat GitHub push protection failures as real defects in the repo state and fix the tracked history before retrying the push
- At least once per day, record git health in the work log:
  - current branch
  - whether the tree is clean or dirty
  - whether local is ahead/behind the remote
  - whether there are unpushed commits
- Do not force-push unless there is explicit user approval or a documented board-level reason
- After a successful push, verify that `origin/main` matches local `HEAD`

## Next Likely Work

- Keep refining task outcome rows so every open workstream has a concrete one-session next action and measurable validation
- Implement the high-value identifier extraction and targeted lookup stage Gemini recommended for the real-photo flow
- Then verify the partially refactored unified candidate pipeline still compiles and passes scanner smoke tests
- Keep this file updated whenever the active objective changes so other sessions can read the handoff state
