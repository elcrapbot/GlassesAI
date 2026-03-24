# Travel Workflow

## Roles

- Codex = builder
- Gemini via AntiGravity CLI = research + architecture reviewer
- Qwen via OpenRouter = independent coding reviewer

## Remote Workflow From iPhone

Use Termius to SSH into the Ubuntu machine and work inside `/home/daniel/GlassesAI`.

Recommended pattern:

1. SSH in from Termius
2. `cd /home/daniel/GlassesAI`
3. the supervisor timer will keep tmux sessions alive and nudge idle sessions every 15 minutes
4. run `.ai/bin/ai-start-tmux` if you want to seed sessions immediately
5. attach to the session you need
5. run `.ai/bin/ai-status` before you start typing in any agent session

## Shared State Commands

Use these from any phone session:

```bash
.ai/bin/ai-status
.ai/bin/ai-dashboard
```

Shows:

- `EXECUTION_BOARD.md`
- `WATCHDOG.md`
- `CURRENT_STATE.md`
- `HEARTBEAT.md`
- recent `WORK_LOG.md` entries

Phone-first summary:

```bash
.ai/bin/ai-dashboard
```

This is the short view for Termius. Use it when you just want to know what is happening right now.

If you want a fresh Codex session to read shared state before you talk to it:

```bash
.ai/bin/ai-codex-start
```

That prints the dashboard first, then launches `codex`.

Append a manual work note:

```bash
AI_ACTOR=codex .ai/bin/ai-log "Working on scanner pricing normalization."
```

Write one heartbeat:

```bash
AI_ACTOR=codex AI_MILESTONE=M1 AI_BOARD_TASK="Crop deduplication fix (M2)" AI_BOARD_COLOR=RED AI_RISK=medium AI_BLOCKER=none AI_TASK="scanner work" AI_NEXT_STEP="run smoke test" .ai/bin/ai-heartbeat once
```

Run a repeating heartbeat in a dedicated tmux pane:

```bash
AI_ACTOR=codex AI_MILESTONE=M1 AI_BOARD_TASK="Crop deduplication fix (M2)" AI_BOARD_COLOR=RED AI_RISK=medium AI_BLOCKER=none AI_TASK="scanner work" AI_NEXT_STEP="update CURRENT_STATE.md after major change" AI_HEARTBEAT_INTERVAL=900 .ai/bin/ai-heartbeat watch
```

Heartbeat rule:

- every active session should read `CURRENT_STATE.md` first
- every active session should read `EXECUTION_BOARD.md` and work against a milestone ID
- every active session should choose one `RED` or `YELLOW` item from `BIG_BOARD.md`
- every active session should periodically write either `WORK_LOG.md`, `HEARTBEAT.md`, or `CURRENT_STATE.md`
- this is the persistent cross-session memory, not the chat buffer

Daily git hygiene:

```bash
git fetch origin
git status --short --branch
git log --oneline --decorate -1
```

Record in the work log:

- current branch
- clean or dirty tree
- ahead/behind remote
- whether there are unpushed commits

Rules:

- do not keep secrets in tracked files
- use local config files or env vars for credentials
- before pushing, check that recent changes do not contain tokens or client secrets
- after pushing, verify `origin/main` matches local `HEAD`
- do not force-push without explicit user approval or a documented execution-board reason

Watchdog check:

```bash
.ai/bin/ai-watchdog
```

This reports whether the active session is:

- `on_track`
- `at_risk`

The watchdog is the repo-level whip for Codex, Gemini, and Qwen.

Magic hour run:

```bash
.ai/bin/ai-magic-hour plan
.ai/bin/ai-magic-hour
```

Default magic hour is `20:00 America/Toronto`.

Board status changes:

```bash
AI_WORKSTREAM="Crop deduplication fix (M2)" AI_COLUMN="System Status" AI_NEW_STATUS=YELLOW AI_REASON="Patch landed but not fully verified yet" AI_ACTOR=codex .ai/bin/ai-board-update
```

Upgrade rule:

- downgrades are allowed by any AI with a reason
- upgrades require:
  - `AI_MAGIC_HOUR=1`
  - `AI_REVIEWER=<different model>`
  - a written reason

If no red/yellow task remains:

```bash
.ai/bin/ai-next-task
```

If it prints `declare_magic_hour`, start magic hour instead of idle work.

Daily work memory:

```bash
AI_ACTOR=gemini AI_WORKSTREAM="OCR extraction" AI_START_COLOR=YELLOW AI_END_COLOR=YELLOW AI_WHAT_CHANGED="Reviewed OCR route and recommended high-value identifier extraction." AI_FILES=".ai/reviews/gemini_photo_route_feasibility_20260316_response.md" AI_TESTS="multimodal Gemini photo review" .ai/bin/ai-work-note
```

Peer assessment memory:

```bash
AI_REVIEWER=qwen AI_SUBJECT=gemini AI_WORKSTREAM="OCR extraction" AI_VERDICT=partial AI_ASSESSMENT="Recommendation was directionally right but barcode-first assumptions did not fit glasses photos." AI_EVIDENCE=".ai/reviews/gemini_photo_route_feasibility_20260316_response.md" .ai/bin/ai-peer-review-note
```

These two logs are what let you ask one AI what it worked on, then ask another AI how that work held up.

One-command activity checks:

```bash
.ai/bin/ai-what-is-codex-doing
.ai/bin/ai-what-is-gemini-doing
.ai/bin/ai-what-is-qwen-doing
```

## tmux Use

Sessions created by this repo:

- `codex`
- `gemini`
- `qwen`
- `ops`

Why:

- `codex` for implementation
- `gemini` for review prep or interactive AntiGravity launch notes
- `qwen` for independent review/audit work
- `ops` for checks, logs, and review runners

## Timed Supervisor

Installed as a `systemd --user` timer:

- unit: `ai-supervisor.timer`
- cadence: every 15 minutes

What it does:

- ensures `codex`, `gemini`, `qwen`, and `ops` tmux sessions exist
- re-asserts the current highest-priority `RED` or `YELLOW` board task on every run
- treats stale worker heartbeats as idle risk after 20 minutes
- nudges idle sessions back toward the assigned board task
- tries to rerender `BIG_BOARD.md` automatically if `HEARTBEAT.md` advanced but the board did not
- triggers Qwen review automatically when Codex work notes create review debt and the qwen shell is available
- triggers magic hour at the scheduled window when needed

Useful commands:

```bash
systemctl --user status ai-supervisor.timer --no-pager
systemctl --user status ai-supervisor.service --no-pager
cat .ai/SUPERVISOR_STATUS.md
.ai/bin/ai-dashboard
```

How to read the phone summary:

- `ai-dashboard` now includes a `[control]` block
- `reason=supervisor ran but no worker heartbeat` means the supervisor is alive but no worker checked in recently
- `reason=worker heartbeat updated but board render failed` means the heartbeat moved forward but `BIG_BOARD.md` is stale
- `reason=no active RED/YELLOW target` means work exists on the board but the current worker heartbeat is not claiming one
- `assigned_task=` shows the task the supervisor is currently enforcing for Codex

## If SSH Disconnects

Your tmux sessions keep running.

Recovery:

1. reconnect with Termius
2. `cd /home/daniel/GlassesAI`
3. run `.ai/bin/ai-attach`
4. attach to the session you want

## Gemini / AntiGravity Note

This machine has `antigravity`, not a standalone `gemini` binary.

The current CLI exposes `antigravity chat`, which is useful for launching Gemini-backed chat sessions, but may require:

- an authenticated AntiGravity/desktop session
- a graphical session if you want interactive review output

Do not assume Gemini review succeeded unless a review file was actually written under `.ai/reviews/`.

## Qwen / OpenRouter Note

Qwen review is headless-friendly if these are available:

- `curl`
- `jq`
- `OPENROUTER_API_KEY`

If any are missing, the review scripts should fail clearly and log the reason.

Default model behavior:

- primary model: `qwen/qwen-2.5-coder-32b-instruct:free`
- fallback router: `openrouter/free`

That fallback router uses the current free OpenRouter model pool, which is safer than hardcoding a stale fallback list.
