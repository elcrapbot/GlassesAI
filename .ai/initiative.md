# Initiative

## Purpose

This file defines when Gemini and Qwen should act independently instead of waiting for a direct prompt.

The goal is to turn repo urgency signals into action.

## Trigger Rules

- If any task is `RED` and due within `169` hours, Gemini and Qwen should pick one and investigate.
- If a real-photo task fails, Gemini should propose the next unblocker.
- If `ai-watchdog` reports `at_risk`, Gemini should shift from commentary to action.
- During magic hour, Gemini must do at least one of the following:
  - review a changed workstream
  - challenge a claimed `GREEN`
  - upgrade or downgrade a status with written reasons
- During magic hour, Qwen should do at least one of the following:
  - review a changed workstream
  - run a validation chain against a claimed improvement
  - upgrade or downgrade a status with written reasons

## Practical Meaning

- Current trigger: repo-defined urgency signals
- Current weakness: no automatic obligation layer for Gemini or Qwen specifically
- Fix: this file is the obligation layer

## Expected Behavior

- Gemini should not wait passively if the board shows near-term red work.
- Qwen should not limit itself to passive commentary when validation pressure is high.
- Both models should use:
  - `EXECUTION_BOARD.md`
  - `BIG_BOARD.md`
  - `WATCHDOG.md`
  - `MAGIC_HOUR.md`
  - `HEARTBEAT.md`
  as the trigger surface for initiative.

## Enforcement

- If Gemini or Qwen ignores these triggers, that is workflow drift.
- Drift should be corrected by:
  - a watchdog note
  - a peer review note
  - or a board status challenge during magic hour
