# Watchdog

## Purpose

This file is the foreman layer for independent agent sessions.

It exists to answer:

- are we on schedule for March 24, 2026
- who owns the current deliverable
- which milestone is overdue or drifting
- which agent has not checked in recently

## Enforcement Rules

- A session without a milestone ID is off-plan.
- A session without a `RED` or `YELLOW` board task is off-plan.
- A milestone with no owner, due date, or next step is at risk.
- A missed heartbeat means the session is stale, not trusted.
- Managed tmux workers now publish per-session heartbeat files under ignored `.ai/heartbeats/`; the shared `HEARTBEAT.md` is refreshed from the freshest sidecar.
- If the supervisor runs and the latest worker heartbeat is older than the idle threshold, treat that as `idle_risk`.
- Worker liveness must distinguish:
  - `active`: non-shell process with a fresh sidecar heartbeat
  - `idle`: shell prompt or inactive worker with a fresh sidecar heartbeat
  - `stuck`: long-running non-shell process with excessive inactivity
  - `dead`: missing tmux session or dead pane
- Self-healing may restart heartbeat sidecars automatically, restart dead sessions automatically, and only restart stuck worker sessions when they are unattached and past the stuck-restart threshold.
- The supervisor re-asserts the highest-priority `RED` or `YELLOW` task every run.
- If `HEARTBEAT.md` advances but `BIG_BOARD.md` does not match it, the board is stale and the supervisor must try to rerender it.
- A claimed review is not real unless the artifact exists under `.ai/reviews/`.
- Codex work notes are review debt until Qwen review clears them or the review gap is surfaced in supervisor state.
- If the board says `at_risk` or `overdue`, the next session should reduce risk before starting new speculative work.

## Heartbeat SLA

- Active sessions: heartbeat every 15 minutes
- Idle-risk threshold: 20 minutes without a fresh worker heartbeat after supervisor enforcement
- Before stopping: update `CURRENT_STATE.md` if the active objective changed

## Current Foreman

- Accountable delivery owner: Codex
- Review pressure: Gemini and Qwen
- Source of whip: `EXECUTION_BOARD.md` plus this watchdog contract
- Control diagnosis lives in `.ai/bin/ai-control-status` and is surfaced in `ai-dashboard`, `ai-status`, and `SUPERVISOR_STATUS.md`
- Live worker inspection and classification live in `.ai/bin/ai-worker-status`
