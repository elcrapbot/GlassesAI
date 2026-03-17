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
- A claimed review is not real unless the artifact exists under `.ai/reviews/`.
- If the board says `at_risk` or `overdue`, the next session should reduce risk before starting new speculative work.

## Heartbeat SLA

- Active sessions: heartbeat every 15 minutes
- Before stopping: update `CURRENT_STATE.md` if the active objective changed

## Current Foreman

- Accountable delivery owner: Codex
- Review pressure: Gemini and Qwen
- Source of whip: `EXECUTION_BOARD.md` plus this watchdog contract
