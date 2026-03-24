# Approvals

## Purpose

This file records special approval-worthy commands, why they matter, and which ones are reasonable to persist when approving from a remote Termius session.

Use this as the phone-side reference before accepting a persisted approval.

## Recommended Persistent Approvals

### 1. AI Supervisor

- Prefix: `["<repo-root>/.ai/bin/ai-supervisor"]`
- Why:
  - lets the timed supervisor manage and nudge live tmux sessions
  - required for the 15-minute autonomous wake-up loop
- Risk level: low to medium
- Persisting this is reasonable: yes

### 2. User systemd control

- Prefix: `["systemctl","--user"]`
- Why:
  - lets the repo install, enable, inspect, and repair the user-level timer/service layer
  - required for `ai-supervisor.timer`
- Risk level: medium
- Persisting this is reasonable: yes

### 3. Qwen review runner

- Prefix: `["bash","<repo-root>/.ai/bin/qwen_review.sh"]`
- Why:
  - lets Codex trigger full Qwen repo reviews
  - required for trailing audit enforcement
- Risk level: low to medium
- Persisting this is reasonable: yes

### 4. Gemini multimodal review runner

- Prefix: `["node","<repo-root>/.ai/bin/gemini_codeassist_multimodal_review.mjs"]`
- Why:
  - lets Codex send a real photo plus prompt to Gemini
  - used for route-feasibility and image-specific review
- Risk level: medium
- Persisting this is reasonable: yes

### 5. Gemini text review runner

- Prefix: `["bash","<repo-root>/.ai/bin/gemini_review.sh"]`
- Why:
  - lets Codex trigger Gemini text/context reviews
  - used for repo review and audit loops
- Risk level: medium
- Persisting this is reasonable: yes

### 6. Scanner smoke test

- Prefix: `["<repo-root>/scanner-api/.venv/bin/python","<repo-root>/scanner-api/smoke_test.py"]`
- Why:
  - lets Codex rerun the scanner smoke path after changes
- Risk level: low
- Persisting this is reasonable: yes

### 7. Scanner handoff smoke test

- Prefix: `["<repo-root>/scanner-api/.venv/bin/python","<repo-root>/scanner-api/handoff_smoke_test.py"]`
- Why:
  - lets Codex verify handoff behavior after scanner or bridge changes
- Risk level: low
- Persisting this is reasonable: yes

## Do Not Broadly Approve

These are too broad and should not be persisted casually:

- `["bash"]`
- `["python3"]`
- `["tmux"]`
- `["node"]`

## Current Notes

- The active automation relies on `ai-supervisor.timer`, not cron.
- The supervisor is currently installed and active.
- Qwen trailing review enforcement depends on being able to run `qwen_review.sh`.
- The supervisor now also reasserts the assigned `RED`/`YELLOW` task, detects stale heartbeats, and tries to self-heal stale board renders.
