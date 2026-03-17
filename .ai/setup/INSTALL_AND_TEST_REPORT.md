# Install And Test Report

## Generated

- Date: 2026-03-16
- Repo: `/home/daniel/GlassesAI`

## Command Detection

| Command | Status | Detail |
|---|---|---|
| `codex` | PASS | found at `/usr/bin/codex` |
| `gemini` | WARN | direct `gemini` command not found |
| `antigravity` | PASS | found at `/usr/bin/antigravity`; `antigravity chat` is available |
| `tmux` | FAIL | not found |
| `jq` | FAIL | not found |
| `curl` | PASS | found at `/usr/bin/curl` |

## Environment Status

| Check | Status | Detail |
|---|---|---|
| current directory | PASS | repo root detected |
| git availability | WARN | `git` is installed, but this folder is not an active git checkout |
| codex CLI | PASS | available |
| Gemini runtime | PASS | available via `antigravity chat`; authentication/UI may still be required |
| `OPENROUTER_API_KEY` | WARN | missing |

## Safe Tests Run

### 1. Environment checker

Command:

```bash
bash /home/daniel/GlassesAI/.ai/bin/check_ai_stack.sh
```

Result:

- PASS
- output saved to [check_ai_stack_latest.md](/home/daniel/GlassesAI/.ai/setup/check_ai_stack_latest.md)

### 2. `ai-status`

Command:

```bash
bash /home/daniel/GlassesAI/.ai/bin/ai-status
```

Result:

- PASS

### 3. `ai-attach`

Command:

```bash
bash /home/daniel/GlassesAI/.ai/bin/ai-attach
```

Result:

- PASS
- printed attach commands for `codex`, `gemini`, and `ops`

### 4. Gemini review script

Command:

```bash
bash /home/daniel/GlassesAI/.ai/bin/gemini_review.sh
```

Result:

- WARN
- graceful failure
- detected `antigravity chat`
- generated a review request file under `.ai/reviews/`
- reported that raw headless Gemini output cannot be captured automatically with the currently available AntiGravity CLI

### 5. Qwen review script

Command:

```bash
bash /home/daniel/GlassesAI/.ai/bin/qwen_review.sh
```

Result:

- WARN
- graceful failure
- blocked by missing `jq`
- also requires `OPENROUTER_API_KEY`

### 6. Combined review runner

Command:

```bash
bash /home/daniel/GlassesAI/.ai/bin/ai-review
```

Result:

- PASS as orchestrator
- Gemini review skipped with clear warning
- Qwen review skipped with clear warning
- summary saved to [latest_review_run.md](/home/daniel/GlassesAI/.ai/setup/latest_review_run.md)

### 7. `ai-start-tmux`

Command:

```bash
bash /home/daniel/GlassesAI/.ai/bin/ai-start-tmux
```

Result:

- WARN
- graceful failure
- `tmux` missing

## Notes

- Helper scripts are executable.
- Inside this Codex sandbox, direct execution of repo scripts returned `Permission denied`, but invocation through `bash <script>` worked normally.
- For Termius/SSH use on the host machine, `bash .ai/bin/<script>` is the safest invocation form.

## Missing Dependencies

Not installed automatically.

Suggested commands:

```bash
apt install tmux
apt install jq
```

If Qwen review is needed:

```bash
export OPENROUTER_API_KEY=your_key_here
export OPENROUTER_MODEL=qwen/qwen-2.5-coder-32b-instruct:free
export OPENROUTER_FALLBACK_MODELS=openrouter/free
```

If interactive Gemini review is needed:

- ensure AntiGravity is authenticated
- use a desktop-capable session for `antigravity chat`
