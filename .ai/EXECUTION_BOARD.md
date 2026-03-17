# Execution Board

## Deadline

- Production-ready target: March 24, 2026
- Today: March 16, 2026
- Primary accountable builder: Codex
- Independent reviewers: Gemini and Qwen

## Coordination Rules

- Codex owns delivery against the March 24 date.
- Gemini and Qwen do not set direction; they review, verify, and escalate risk.
- Every active session must read `CURRENT_STATE.md` and this board before starting major work.
- Every active session must write a heartbeat or work-log note during the session.
- Any task without an owner, due date, or next step is considered at risk.

## Milestones

| ID | Due | Owner | Status | Risk | Deliverable | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| M1 | 2026-03-16 | Codex | in_progress | medium | Ordered issue backlog from reviews plus execution controls | Execution board and heartbeat/watchdog tooling being installed |
| M2 | 2026-03-17 | Codex | pending | medium | Crop generation and deduplication fixed and verified on a cluttered image | High-value correctness item |
| M3 | 2026-03-18 | Codex | pending | medium | Handoff contract clarified in code and docs | Decide shared-path only vs URL fallback |
| M4 | 2026-03-19 | Codex | pending | medium | Async scan path no longer blocks the event loop | Re-run smoke/manual scan |
| M5 | 2026-03-20 | Codex | pending | medium | Barcode handling tightened with tests | Barcode is fallback-only for glasses photos but code still needs correctness |
| M6 | 2026-03-21 | Codex | pending | high | Core scanner unit tests added | Required for production-readiness claim |
| M7 | 2026-03-22 | Codex | pending | medium | Bridge tests and protocol cleanup added | Reduce transport ambiguity |
| M8 | 2026-03-23 | Codex + Gemini + Qwen | pending | medium | Fresh review cycle complete and one follow-up fix landed | Review artifacts must exist on disk |
| M9 | 2026-03-24 | Codex | pending | medium | Final resume package and production-readiness summary | Final handoff state for return |

## Agent Lanes

| Agent | Lane | Required Output |
| --- | --- | --- |
| Codex | Build, tests, execution management | Code changes, verification, board updates |
| Gemini | Architecture and route feasibility review | Review artifact under `.ai/reviews/` plus summary |
| Qwen | Independent code/runtime audit | Review artifact under `.ai/reviews/` plus findings |

## Current Focus

- Active milestone: M1
- Current task: install milestone-aware coordination so parallel sessions report against the March 24 schedule
- Next scheduled build milestone after M1: M2 crop generation and deduplication

## Schedule Health

- Overall status: at_risk until core test coverage and crop fixes land
- Main current risk: parallel agents can drift unless heartbeats are tied to milestone IDs
- Immediate mitigation: require milestone-aware heartbeat entries and expose overdue status in `ai-status`
