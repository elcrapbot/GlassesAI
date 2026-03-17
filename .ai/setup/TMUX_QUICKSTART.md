# tmux Quickstart

## Create Session

```bash
tmux new -s codex
```

## List Sessions

```bash
tmux ls
```

## Attach

```bash
tmux attach -t codex
```

Other sessions:

```bash
tmux attach -t gemini
tmux attach -t qwen
tmux attach -t ops
```

## Shared State

After attaching, read the shared markdown state first:

```bash
cd /home/daniel/GlassesAI
.ai/bin/ai-status
.ai/bin/ai-dashboard
```

For a long-running session, keep a heartbeat in a second pane:

```bash
AI_ACTOR=codex AI_MILESTONE=M1 AI_BOARD_TASK="Crop deduplication fix (M2)" AI_BOARD_COLOR=RED AI_RISK=medium AI_BLOCKER=none AI_TASK="current task" AI_NEXT_STEP="next concrete step" .ai/bin/ai-heartbeat watch
```

Check if the session is still on plan:

```bash
.ai/bin/ai-watchdog
```

Run the daily audit window:

```bash
.ai/bin/ai-magic-hour
```

Supervisor status:

```bash
systemctl --user status ai-supervisor.timer --no-pager
cat /home/daniel/GlassesAI/.ai/SUPERVISOR_STATUS.md
```

## Detach

Press:

```text
Ctrl-b d
```

## Kill Session

```bash
tmux kill-session -t codex
```
