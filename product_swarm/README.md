# Product Swarm

Local-first multi-engine product-identification swarm for one source image.

Pipeline:

```text
source image
-> crop detection
-> crop filtering
-> crop dedupe
-> evidence extraction
-> job queue
-> concurrent engine workers
-> candidate parsing
-> candidate normalization
-> scoring / fusion
-> final ranked output JSON
```

## Folder Tree

```text
product_swarm/
  app/
    __init__.py
    agent_contracts.py
    main.py
    config.py
    models.py
    db.py
    queue.py
    logging_utils.py
    evidence.py
    query_builder.py
    scorer.py
    fusion.py
    graph_state.py
    orchestrator_graph.py
    langgraph_runner.py
    llm_router.py
    openrouter_client.py
    review_packets.py
    state_manager.py
    token_budget.py
    persistence.py
    cropper/
      __init__.py
      detect.py
      filter.py
      dedupe.py
    engines/
      __init__.py
      base.py
      amazon_engine.py
      browser_use.py
      china_engine.py
      ocr_engine.py
      generic_web_engine.py
      navigation_utils.py
      selectors.py
      parser_utils.py
    utils/
      __init__.py
      files.py
      images.py
      text.py
  scripts/
    bootstrap.sh
    bootstrap_openrouter_env.sh
  data/
  tests/
    ...
  qwen_review_prompt.md
  requirements.txt
  .env.example
  README.md
```

## Features

- CLI-first runner: `python -m app.main --image /path/to/image.jpg`
- Optional LangGraph orchestration mode: `python -m app.main --image /path/to/image.jpg --use-langgraph`
- Resume support: `python -m app.main --resume-job JOB_ID`
- Review packet replay: `python -m app.main --review-packet /path/to/packet.json`
- Benchmark compare: `python -m app.main --compare-benchmark BASELINE_JOB CANDIDATE_JOB`
- SQLite job storage for jobs, crops, engine runs, candidates, artifacts
- Deterministic job folder per source image
- Optional OCR via Tesseract through `pytesseract`
- Playwright browser workers for Amazon, China-source, and generic web engines
- Shared Playwright navigation layer with reranking, gatekeeper checks, UI-map capture, and bounded backtracking
- Thin LangGraph orchestration above existing engines
- Shared state summaries, token budgets, review packets, and OpenRouter model routing policy
- Graceful degradation if Playwright or Tesseract is unavailable
- Failure screenshots and HTML artifacts for browser errors
- Low-resource mode for older hardware

Agent-facing maintenance instructions live in:

- `/home/daniel/GlassesAI/AGENTS.md`
- `/home/daniel/GlassesAI/docs/SMOKE_TEST_CYCLE.md`
- `/home/daniel/GlassesAI/docs/FAILED_JOB_DURABILITY_CHECKS.md`
- `/home/daniel/GlassesAI/docs/RESUME_CHECKPOINT_CHECKS.md`
- `/home/daniel/GlassesAI/docs/BROWSER_VALIDATION_CYCLE.md`
- `/home/daniel/GlassesAI/docs/LLM_ROUTING_CHECKS.md`

## Install

```bash
cd /home/daniel/GlassesAI/product_swarm
./scripts/bootstrap.sh
```

Dry-run the bootstrap first if you want to see every action without modifying the environment:

```bash
cd /home/daniel/GlassesAI/product_swarm
./scripts/bootstrap.sh --dry-run
```

Tesseract OCR binary is also needed on the machine:

```bash
sudo apt-get update
sudo apt-get install -y tesseract-ocr
```

What `bootstrap.sh` actually does:

- checks Python 3.11+
- creates `.venv` if missing
- installs `requirements.txt`
- installs Playwright Chromium only if the browser is missing
- ensures `data/` and the LangGraph checkpoint parent directory are writable
- creates `.env` from `.env.example` if missing
- warns if `tesseract` is not installed
- prints exact next commands

If `.env` or `.venv` are missing, rerunning `./scripts/bootstrap.sh` is safe.

## Run

```bash
cd /home/daniel/GlassesAI/product_swarm
. .venv/bin/activate
PYTHONPATH=. python -m app.main --image /path/to/image.jpg
```

LangGraph mode:

```bash
cd /home/daniel/GlassesAI/product_swarm
. .venv/bin/activate
PYTHONPATH=. python -m app.main --image /path/to/image.jpg --use-langgraph
```

Internal browser probe:

```bash
cd /home/daniel/GlassesAI/product_swarm
. .venv/bin/activate
PYTHONPATH=. python -m app.main --browser-probe
```

The probe uses the same internal browser launch helper as production, but instead of running crop/query engines it opens a trivial `data:` URL and writes:

- `data/browser_probe/browser_probe_result.json`
- `data/browser_probe/artifacts/runtime/browser_launch/launch_diagnostics.json`

Use it to isolate launch/runtime mismatches before debugging selectors or parsing.

If `--browser-probe` succeeds in your normal shell but fails in a restricted sandboxed runner, treat that as an environment mismatch first. The probe now logs the effective selected launch config and writes full launch diagnostics under `artifacts/runtime/browser_launch/`.

Long-run lifecycle notes for browser-backed jobs are in [docs/LONG_RUN_LIFECYCLE.md](docs/LONG_RUN_LIFECYCLE.md).

Retrieval benchmark loop:

Every run now writes `data/<job_id>/benchmark_summary.json` with a compact scorecard:

- `num_crops`
- `num_queries`
- `num_engine_runs`
- `browser_engines_with_page_loads`
- `raw_links_found`
- `normalized_candidates_emitted`
- `top_candidate_evidence_tier`
- `ocr_only_result`
- `browser_backed_result`

Run a benchmark on a real image:

```bash
cd /home/daniel/GlassesAI/product_swarm
. .venv/bin/activate
PYTHONPATH=. python -m app.main --image "/home/daniel/GlassesAI/Test Photos/IMG_3801.JPG"
```

Compare two runs for the same image:

```bash
cd /home/daniel/GlassesAI/product_swarm
. .venv/bin/activate
PYTHONPATH=. python -m app.main --compare-benchmark IMG_3801-6a0d8ea09b-run07 IMG_3801-6a0d8ea09b-run13
```

The compare command writes:

- `data/<candidate_job_id>/benchmark_compare_to_<baseline_job_id>.json`

Meaningful improvement means at least one of:

- more normalized candidates emitted
- a browser-backed top result where the baseline was OCR-only
- a stronger top evidence tier

Exact LangGraph flow:

```text
detect_crops
-> extract_evidence
-> build_queries
-> plan_engines
-> run_engine_batch
-> gatekeeper_review (only if blocked/dead-end pages were detected)
-> dead_end_recovery (only if review chose backtrack/retry)
-> fuse_candidates
-> emit_result
```

The graph stays thin:

- crop detection, evidence extraction, and engine execution still live in the existing runtime modules
- graph state stores IDs, summaries, counters, and artifact paths
- raw screenshots and HTML stay on disk under `artifacts/`
- SQLite remains the durable source of truth for jobs, candidates, and artifacts

Resume an existing LangGraph job:

```bash
cd /home/daniel/GlassesAI/product_swarm
. .venv/bin/activate
PYTHONPATH=. python -m app.main --resume-job JOB_ID
```

Resume expects:

- `data/<job_id>/state_summary.json`
- `data/<job_id>/state_resume.json`
- any referenced review packet under `data/<job_id>/review_packets/`

If `state_resume.json` is missing, resume now fails explicitly instead of silently attempting a partial restore from the compact summary alone.

Apply a review packet and resume:

```bash
cd /home/daniel/GlassesAI/product_swarm
. .venv/bin/activate
PYTHONPATH=. python -m app.main --review-packet data/<job_id>/review_packets/<packet>.json
```

Review packet flow:

1. LangGraph run writes `review_packets/*.json` when a blocked page or unresolved crop needs review.
2. The packet stays human-readable JSON with:
   - `packet_id`
   - `job_id`
   - `crop_id`
   - `creation_reason`
   - `status`
   - `artifact_paths`
   - `review_action`
3. A reviewer adds a structured `review_action` to the packet while it is still `status="pending"`.
4. `--review-packet` validates the packet, marks it `applied`, records `resume_next_node`, copies the action into saved graph state, and resumes.

Packet lifecycle rules:

- packet filenames are deterministic and non-overwriting per crop/reason, for example:
  - `crop-000-authorization-or-bot-gate-001.json`
  - `crop-000-no-candidates-001.json`
- malformed packets are rejected during load/validation
- `pending` packets cannot already have `applied_at` or `resume_next_node`
- `applied` packets must include both a `review_action` and `applied_at`
- duplicate replay of an already applied packet is rejected
- missing artifact paths can be detected explicitly by packet validation
- packet JSON stays compact; screenshots and HTML remain on disk under `artifacts/`

Inspect OpenRouter policy:

```bash
cd /home/daniel/GlassesAI/product_swarm
./scripts/bootstrap_openrouter_env.sh
```

Dry-run the OpenRouter environment check:

```bash
cd /home/daniel/GlassesAI/product_swarm
./scripts/bootstrap_openrouter_env.sh --dry-run
```

Check a specific env file:

```bash
cd /home/daniel/GlassesAI/product_swarm
./scripts/bootstrap_openrouter_env.sh --env-file /path/to/.env
```

## Output

Each run writes:

- `data/<job_id>/final_result.json`
- `data/<job_id>/failure_summary.json` on unhandled job failure
- `data/<job_id>/crops/`
- `data/<job_id>/artifacts/`
- `data/<job_id>/logs/job.jsonl`
- `data/<job_id>/retrieval_funnel_summary.json`
- `data/jobs.db`

Terminal browser-backed runs now always aim to leave one of these states:

- success:
  - `final_result.json`
  - `browser_validation_summary.json`
  - DB status `completed`
- failure:
  - `failure_summary.json`
  - `browser_validation_summary.json`
  - `artifacts/runtime/failures/traceback.txt`
  - DB status `failed`
- `data/langgraph_checkpoints.db`

Failed state means the run terminated with an unhandled exception after a job record was created. In that case:

- the DB job row is marked `failed`
- `jobs.failed_at` is set
- `data/<job_id>/failure_summary.json` is written
- the full traceback is written to `data/<job_id>/artifacts/runtime/failures/traceback.txt`

Inspect failure artifacts before resuming:

```bash
cd /home/daniel/GlassesAI/product_swarm
cat data/<job_id>/failure_summary.json
cat data/<job_id>/artifacts/runtime/failures/traceback.txt
```

For LangGraph jobs, a failed run does not automatically become healthy again. Only an explicit:

- `PYTHONPATH=. python -m app.main --resume-job JOB_ID`
- or `PYTHONPATH=. python -m app.main --review-packet data/<job_id>/review_packets/<packet>.json`

will reopen the job and transition it back to `running`.

Navigation artifacts include:

- `artifacts/<crop_id>/<engine>/ui_map/*.json`
- `artifacts/<crop_id>/<engine>/ui_map/*.png`
- `artifacts/<crop_id>/<engine>/navigation/*.json`
- `artifacts/<crop_id>/<engine>/navigation/*.png`
- `review_packets/*.json`
- `state_summary.json`

LangGraph debugging files:

- `state_summary.json`
- `state_resume.json`
- `langgraph_checkpoints.db` stores the actual continuation state for graph resume

Real resume story:

- `state_summary.json` and `state_resume.json` remain the human-readable/debugging layer
- `langgraph_checkpoints.db` is the actual continuation source when a checkpoint exists
- `--resume-job JOB_ID` now prefers the latest checkpoint for that `thread_id`
- if no checkpoint exists, resume falls back to the existing JSON summary path

Checkpoint-related logs:

- `graph_checkpoint_configured`
- `graph_checkpoint_saved`
- `graph_checkpoint_loaded`
- `graph_resume_point`
  - latest compact persisted graph state
  - includes `current_node`, `next_node`, `transition_log`, `node_timings`, `resume_count`
- `state_resume.json`
  - fuller persisted state used by the actual resume path
  - includes rehydratable crop payloads and outputs
- `logs/job.jsonl`
  - includes `graph_transition` events with per-node elapsed time
  - includes `graph_state_persisted` after each node snapshot is written
  - includes `review_packet_created` and `review_packet_applied` events with reasons and resume targets

Browser debugging files:

- `artifacts/<crop_id>/<engine>/ui_map/`
- `artifacts/<crop_id>/<engine>/navigation/`
- `artifacts/<crop_id>/<engine>/failures/`
- `browser_validation_summary.json`

If `BROWSER_DEBUG_MODE=true`, the browser layer also writes extra `*.trace.json` navigation traces.
If `BROWSER_VALIDATION_MODE=true` or `--browser-validate` is used, the run also forces bounded browser validation mode:

- `worker_count` is capped to `1`
- `max_pages_per_query` is capped to `2`
- debug navigation traces are enabled
- `browser_validation_summary.json` is written at job completion

## Sample Output Schema

```json
{
  "job_id": "image-1234567890",
  "source_image": "/path/to/image.jpg",
  "num_crops": 3,
  "num_queries": 12,
  "num_engine_runs": 12,
  "num_candidates": 18,
  "top_products": [
    {
      "engine": "amazon_engine",
      "source": "amazon",
      "crop_id": "crop_000",
      "query": "brand model",
      "title": "Example Product",
      "url": "https://example.com/product",
      "image_url": "https://example.com/image.jpg",
      "price": "$19.99",
      "brand": "Example",
      "model": "ABC-1234",
      "raw_confidence": 0.45,
      "signals": {
        "ocr_overlap": 0.6,
        "model_overlap": 1.0,
        "brand_match": 1.0,
        "image_similarity": 0.4,
        "cross_engine_support": 0.5
      },
      "normalized_score": 1.12,
      "raw": {}
    }
  ],
  "crop_results": []
}
```

## Notes

- Amazon engine is browser-driven only. No official Amazon API usage.
- China engine is browser-driven and currently uses Taobao/JD text-query flows, with isolated places to tune selectors and image-driven navigation later.
- Generic web engine uses a regular search engine plus page parsing.
- The China engine does not claim any private image-search API. Current flows are public browser text-query flows only.
- OCR engine is local and contributes evidence-derived candidates.
- The browser layer now captures interactive elements with coordinates, action type, and selector hints so a follow-on agent can choose the next button or link from saved artifacts.
- Dead-end handling is conservative: assess once, snapshot the page, optionally backtrack, then move to the next candidate URL.
- LangGraph mode keeps SQLite as the source of truth and wraps the existing swarm steps as graph nodes rather than replacing the engines.
- LangGraph node transitions are explicit and persisted after each node. Resume uses the saved `next_node` plus rehydrated payloads/runtime state rather than restarting from scratch.
- Browser navigation is bounded and conservative:
  - per-query page visits are capped
  - already-attempted URLs are skipped
  - blocked/no-result/error pages are classified as dead ends
  - failures degrade to artifacts plus logs instead of crashing the job

## Browser Constraints

- Live retailer pages can block automation with sign-in, CAPTCHA, rate limits, or bot checks.
- Public selectors on Amazon, Taobao, JD, and generic search pages can drift.
- Older Linux machines may run browser contexts slowly even when the code is correct.
- `NO_NETWORK=true` or `TEST_MODE=true` disables browser launch for local smoke tests.
- Real-run confidence means observed browser behavior is classified and summarized, not that a given public site path is guaranteed stable.
- This repo does not claim validated reverse-image automation support for Amazon, Taobao, or JD beyond the public browser paths currently implemented.

## Browser Troubleshooting

- If product pages are not opening reliably:
  - set `BROWSER_DEBUG_MODE=true`
  - or run with `--browser-validate` for a bounded high-trace pass
  - inspect `artifacts/<crop_id>/<engine>/failures/`
  - inspect `artifacts/<crop_id>/<engine>/navigation/`
  - inspect `artifacts/<crop_id>/<engine>/ui_map/`
  - inspect `browser_validation_summary.json`
- If Chromium fails to launch:
  - rerun `python -m playwright install chromium`
  - confirm the system browser path if using `PLAYWRIGHT_EXECUTABLE_PATH`
  - use `NO_NETWORK=true` for local-only smoke validation
- If you see repeated bad result pages:
  - the current browser layer now skips previously attempted URLs per crop/engine pass
  - inspect `job.jsonl` for gatekeeper/dead-end reasoning
- `browser_validation_summary.json` contains:
  - page load outcomes
  - gatekeeper decision counts
  - dead-end counts
  - retry counts
  - parser success/failure counts
  - per-engine candidate confidence summaries
- Shared state stores IDs, summaries, artifact paths, and compact counters rather than raw HTML or screenshots. Raw browser artifacts stay on disk to save tokens, reduce latency, and make failures easier to debug.
- Each agent sees minimum required context only:
  - orchestrator gets compact state summaries
  - evidence/query/fusion get crop-level structured summaries
  - navigation review gets packet JSON plus UI-map artifacts
  - screenshots stay out of global state to avoid large state payloads and hallucination-prone context mixing
- Local heuristics run before OpenRouter calls. The system escalates to LLM review only when heuristics are uncertain, a page is blocked, or candidate fusion is weak.
- Free-tier OpenRouter limits are enforced through per-job, per-crop, and per-page caps. When budgets are hit, the system downgrades to heuristics rather than failing silently.
- Model assignments are config-driven through `.env` so you can swap free-tier assignments later without patching code.
- First-run note: if OpenRouter is enabled but unreachable, orchestration falls back to local heuristics. The async graph path now uses an async HTTP client for OpenRouter so slow remote calls do not block the event loop, but they still consume wall-clock time and budget.

## LLM Escalation Behavior

The LLM layer is heuristics-first and budget-capped.

Escalation order:

1. local heuristic decision
2. OpenRouter primary model for the agent role
3. configured fallback models for that role
4. heuristic fallback again if:
   - the API key is missing
   - OpenRouter is disabled
   - the job budget is exhausted
   - the crop budget is exhausted
   - the page-review budget is exhausted
   - the client times out or the provider fails
   - the model policy is invalid

Current enforced caps:

- per job: `MAX_LLM_CALLS_PER_JOB`
- per crop: `MAX_LLM_CALLS_PER_CROP`
- per page review: `MAX_REVIEW_CALLS_PER_PAGE`

Each routed LLM decision writes a structured `llm_router_decision` log entry to `logs/job.jsonl` with:

- `agent_name`
- `mode` (`llm` or `heuristic`)
- `reason`
- `model`
- `fallback_used`
- `retry_count`
- `provider_sort`
- `timeout_seconds`
- `max_output_tokens`
- `attempts`

Each real provider attempt also writes:

- `llm_call_started`
- `llm_call_finished`

Those entries include:

- `agent_name`
- `model`
- `fallback_used`
- `retry_count`
- `duration_ms`
- `provider_sort`
- `timeout_seconds`
- `max_output_tokens`
- `outcome`

In LangGraph mode, OpenRouter calls are routed through an async wrapper that offloads the blocking HTTP client to a worker thread. That keeps orchestration responsive without changing model policy, fallback order, or budget enforcement.

## Next Tuning

- Tune live selectors for Amazon, Taobao, and JD on the target machine.
- Add stronger JS-blob page parsing for sites that hide product data in script state.
- Replace the current lightweight OpenRouter prompts with task-specific structured prompts once real budget traces are collected.
- Tighten LangGraph resume semantics with checkpoint-backed partial node continuation after the current state-summary path is proven stable.
