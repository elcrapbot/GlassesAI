from __future__ import annotations

import traceback
from pathlib import Path

from app.agent_contracts import ReviewPacketAction
from app.benchmarking import write_benchmark_summary
from app.browser_validation import write_browser_validation_summary
from app.config import Settings
from app.graph_state import create_initial_state
from app.langgraph_checkpoint import SQLiteLangGraphSaver
from app.logging_utils import JsonLogger
from app.main import (
    build_job_runtime,
    open_job_runtime,
)
from app.models import (
    Candidate,
    CropEngineOutput,
    CropEvidence,
    CropPayload,
    CropRecord,
    CropResult,
    SearchQuery,
)
from app.orchestrator_graph import clear_runtime_cache, compile_swarm_graph, seed_runtime_cache
from app.retrieval_funnel import write_retrieval_funnel_summary
from app.review_packets import apply_review_action, load_review_packet, validate_review_packet
from app.state_manager import (
    RESUME_STATE_FILENAME,
    STATE_FILENAME,
    has_resume_state,
    load_state,
    normalize_loaded_state,
    persist_state,
)


async def run_langgraph_job(image_path: Path, settings: Settings) -> dict[str, object]:
    runtime = build_job_runtime(image_path=image_path, settings=settings)
    runtime["logger"].log("run_start", job_id=runtime["job_id"], mode="langgraph", image_path=str(image_path))
    saver = _build_checkpoint_saver(settings)
    graph = compile_swarm_graph(settings, checkpointer=saver)
    await seed_runtime_cache(runtime, settings)
    state = create_initial_state(image_path=image_path, settings=settings)
    state.update(
        {
            "job_id": runtime["job_id"],
            "job_dir": runtime["job_dir"],
            "checkpoint_db_path": str(settings.langgraph_checkpoint_sqlite_path),
        }
    )
    config = _graph_config(runtime["job_id"])
    runtime["logger"].log(
        "graph_checkpoint_configured",
        job_id=runtime["job_id"],
        checkpoint_db=str(settings.langgraph_checkpoint_sqlite_path),
    )
    return await _execute_graph(graph=graph, state=state, config=config, input_value=state)


async def resume_langgraph_job(job_id: str, settings: Settings) -> dict[str, object]:
    job_dir = settings.output_dir / job_id
    saver = _build_checkpoint_saver(settings)
    graph = compile_swarm_graph(settings, checkpointer=saver)
    config = _graph_config(job_id)

    if saver.has_checkpoint(job_id):
        checkpoint_state = await graph.aget_state(config)
        checkpoint_values = normalize_loaded_state(dict(checkpoint_state.values))
        if has_resume_state(job_dir):
            summary_state = normalize_loaded_state(load_state(job_dir))
            state = _merge_checkpoint_and_summary_state(checkpoint_values, summary_state)
        else:
            state = checkpoint_values
        await _restore_runtime_state(job_id=job_id, settings=settings, state=state, job_dir=job_dir)
        logger = JsonLogger(job_dir / "logs" / "job.jsonl")
        logger.log(
            "graph_checkpoint_loaded",
            job_id=job_id,
            checkpoint_db=str(settings.langgraph_checkpoint_sqlite_path),
            checkpoint_id=checkpoint_state.config["configurable"].get("checkpoint_id"),
            next_nodes=list(checkpoint_state.next),
        )
        persist_state(job_dir, state)
        logger.log(
            "graph_resume_point",
            job_id=job_id,
            resume_source="checkpoint",
            next_node=state.get("next_node"),
            graph_next=list(checkpoint_state.next),
            resume_count=state.get("resume_count"),
        )
        return await _execute_graph(graph=graph, state=state, config=config, input_value=None)

    if not has_resume_state(job_dir):
        raise RuntimeError(f"missing_resume_state:{job_dir / RESUME_STATE_FILENAME}")
    state = normalize_loaded_state(load_state(job_dir))
    await _restore_runtime_state(job_id=job_id, settings=settings, state=state, job_dir=job_dir)
    logger = JsonLogger(job_dir / "logs" / "job.jsonl")
    logger.log(
        "graph_checkpoint_missing_fallback",
        job_id=job_id,
        checkpoint_db=str(settings.langgraph_checkpoint_sqlite_path),
        next_node=state.get("next_node"),
    )
    logger.log(
        "graph_resume_point",
        job_id=job_id,
        resume_source="state_summary",
        next_node=state.get("next_node"),
        resume_count=state.get("resume_count"),
    )
    persist_state(job_dir, state)
    return await _execute_graph(graph=graph, state=state, config=config, input_value=state)


async def apply_review_and_resume(packet_path: Path, settings: Settings) -> dict[str, object]:
    packet = validate_review_packet(load_review_packet(packet_path), require_existing_artifacts=False)
    review_action = packet.get("review_action")
    if not isinstance(review_action, dict):
        raise RuntimeError("review_packet_missing_action")
    resume_next_node = _next_node_for_review_packet(packet)
    applied_packet = apply_review_action(
        packet_path,
        action=ReviewPacketAction(**review_action),
        resume_next_node=resume_next_node,
    )
    job_dir = settings.output_dir / str(packet["job_id"])
    logger = JsonLogger(job_dir / "logs" / "job.jsonl")
    logger.log(
        "review_packet_applied",
        packet_id=applied_packet["packet_id"],
        crop_id=applied_packet["crop_id"],
        creation_reason=packet.get("creation_reason"),
        decision=review_action.get("decision"),
        reason=review_action.get("reason"),
        packet_path=str(packet_path),
        resume_next_node=resume_next_node,
    )
    state = normalize_loaded_state(load_state(job_dir))
    crop_id = str(applied_packet["crop_id"])
    review_actions = dict(state.get("review_actions", {}))
    review_actions[crop_id] = review_action
    state["review_actions"] = review_actions
    state["resume_count"] = int(state.get("resume_count", 0)) + 1
    state["next_node"] = resume_next_node
    state["trace_log"] = state.get("trace_log", []) + [
        {
            "node": "review_packet_replay",
            "packet_id": applied_packet["packet_id"],
            "decision": review_action.get("decision"),
            "resume_next_node": resume_next_node,
        }
    ]
    state["transition_log"] = state.get("transition_log", []) + [
        {
            "from": "review_packet_replay",
            "to": resume_next_node,
            "decision": review_action.get("decision"),
            "packet_id": applied_packet["packet_id"],
        }
    ]
    persist_state(job_dir, state)
    saver = _build_checkpoint_saver(settings)
    if saver.has_checkpoint(str(packet["job_id"])):
        graph = compile_swarm_graph(settings, checkpointer=saver)
        await graph.aupdate_state(
            _graph_config(str(packet["job_id"])),
            {
                "review_actions": state["review_actions"],
                "review_packets": state["review_packets"],
                "next_node": resume_next_node,
                "resume_count": state["resume_count"],
                "trace_log": state["trace_log"],
                "transition_log": state["transition_log"],
            },
            as_node="review_packet_replay",
        )
    return await resume_langgraph_job(str(packet["job_id"]), settings)


def _next_node_for_review_packet(packet: dict[str, object]) -> str:
    page_summary = packet.get("page_summary")
    if isinstance(page_summary, dict) and page_summary.get("reason") == "no_candidates":
        return "fuse_candidates"
    return "dead_end_recovery"


async def _restore_runtime_state(*, job_id: str, settings: Settings, state: dict[str, object], job_dir: Path) -> dict[str, object]:
    state["settings"] = settings
    state["resume_count"] = int(state.get("resume_count", 0)) + 1
    source_image = str(state.get("source_image") or state.get("image_path") or "")
    runtime = open_job_runtime(job_id=job_id, source_image=source_image, settings=settings, job_dir=job_dir)
    await seed_runtime_cache(runtime, settings)
    state["crop_payloads"] = _rehydrate_crop_payloads(state)
    if "crops" in state:
        state["crops"] = [crop for crop, _evidence, _queries in state["crop_payloads"]]
    if "crop_outputs" in state:
        state["crop_outputs"] = _rehydrate_crop_outputs(state["crop_outputs"])
    if "all_candidates" in state:
        state["all_candidates"] = [Candidate(**candidate) for candidate in state["all_candidates"]]
    if "crop_results" in state:
        state["crop_results"] = [CropResult(**result) if isinstance(result, dict) else result for result in state["crop_results"]]
    return runtime


async def _execute_graph(*, graph, state: dict[str, object], config: dict[str, object], input_value) -> dict[str, object]:
    try:
        result = await graph.ainvoke(input_value, config=config)
        return result["final_result"]
    except BaseException as exc:
        _record_graph_failure(state=state, error=exc)
        raise
    finally:
        job_id = state.get("job_id")
        if isinstance(job_id, str):
            await clear_runtime_cache(job_id)


def _record_graph_failure(*, state: dict[str, object], error: BaseException) -> None:
    job_id = state.get("job_id")
    source_image = str(state.get("source_image") or state.get("image_path") or "")
    if not isinstance(job_id, str) or "settings" not in state:
        return
    runtime = open_job_runtime(
        job_id=job_id,
        source_image=source_image,
        settings=state["settings"],
        job_dir=Path(state["job_dir"]) if not isinstance(state["job_dir"], Path) else state["job_dir"],
    )
    persistence = runtime["persistence"]
    logger = runtime["logger"]
    state_summary_path = _persist_failed_graph_state(state)
    validation_path = write_browser_validation_summary(
        persistence.job_dir,
        browser_validation_mode=state["settings"].browser_validation_mode,
    )
    funnel_path = write_retrieval_funnel_summary(persistence.job_dir)
    benchmark_path = write_benchmark_summary(persistence.job_dir)
    failure = persistence.finalize_job_failure(
        job_id=job_id,
        source_image=source_image,
        mode="langgraph",
        stage=str(state.get("current_node") or state.get("next_node") or "langgraph"),
        error=error,
        traceback_text="".join(traceback.format_exception(type(error), error, error.__traceback__)),
        last_state_summary_path=state_summary_path,
        browser_validation_summary_path=validation_path,
    )
    logger.log(
        "failure_finalized",
        job_id=job_id,
        stage="langgraph",
        current_node=state.get("current_node"),
        next_node=state.get("next_node"),
        error=type(error).__name__,
        failure_summary=str(persistence.job_dir / "failure_summary.json"),
        traceback_path=failure["traceback_path"],
        last_known_state_summary_path=failure["last_known_state_summary_path"],
        browser_validation_summary_path=failure["browser_validation_summary_path"],
    )
    logger.log("retrieval_funnel_summary_written", job_id=job_id, path=str(funnel_path))
    logger.log("benchmark_summary_written", job_id=job_id, path=str(benchmark_path))
    logger.log("terminal_status_update", job_id=job_id, status="failed", failed_at=failure["failed_at"])
    runtime["connection"].close()


def _persist_failed_graph_state(state: dict[str, object]) -> Path | None:
    job_dir = state.get("job_dir")
    if not isinstance(job_dir, Path):
        return None
    try:
        return persist_state(job_dir, state)
    except Exception:
        fallback = job_dir / STATE_FILENAME
        return fallback if fallback.exists() else None


def _build_checkpoint_saver(settings: Settings) -> SQLiteLangGraphSaver:
    return SQLiteLangGraphSaver(settings.langgraph_checkpoint_sqlite_path, output_dir=settings.output_dir)


def _graph_config(job_id: str) -> dict[str, object]:
    return {"configurable": {"thread_id": job_id, "checkpoint_ns": ""}}


def _merge_checkpoint_and_summary_state(checkpoint_state: dict[str, object], summary_state: dict[str, object]) -> dict[str, object]:
    merged = dict(summary_state)
    merged.update(checkpoint_state)
    for key in ("review_actions", "review_packets", "trace_log", "transition_log", "node_timings"):
        if key in summary_state and key not in checkpoint_state:
            merged[key] = summary_state[key]
    return merged


def _rehydrate_crop_payloads(state: dict[str, object]) -> list[CropPayload]:
    payloads = state.get("crop_payloads")
    if isinstance(payloads, list) and payloads:
        rehydrated: list[CropPayload] = []
        for item in payloads:
            payload = _rehydrate_payload_tuple(item)
            if payload is not None:
                rehydrated.append(payload)
        if rehydrated:
            return rehydrated

    crop_records = state.get("crops", [])
    evidence_by_crop = state.get("evidence_by_crop", {})
    query_sets_by_crop = state.get("query_sets_by_crop", {})
    rebuilt: list[CropPayload] = []
    for crop in crop_records:
        if not isinstance(crop, dict):
            continue
        crop_record = CropRecord(**crop)
        evidence = evidence_by_crop.get(crop_record.crop_id, {})
        queries = query_sets_by_crop.get(crop_record.crop_id, [])
        if isinstance(evidence, dict):
            rebuilt.append(
                (
                    crop_record,
                    CropEvidence(**evidence),
                    [SearchQuery(**query) for query in queries if isinstance(query, dict)],
                )
            )
    return rebuilt


def _rehydrate_crop_outputs(payloads: object) -> list[CropEngineOutput]:
    outputs: list[CropEngineOutput] = []
    if not isinstance(payloads, list):
        return outputs
    for item in payloads:
        output = _rehydrate_output_tuple(item)
        if output is not None:
            outputs.append(output)
    return outputs


def _rehydrate_payload_tuple(item: object) -> CropPayload | None:
    if not isinstance(item, (list, tuple)) or len(item) != 3:
        return None
    crop, evidence, queries = item
    if not isinstance(crop, dict) or not isinstance(evidence, dict) or not isinstance(queries, list):
        return None
    return (
        CropRecord(**crop),
        CropEvidence(**evidence),
        [SearchQuery(**query) for query in queries if isinstance(query, dict)],
    )


def _rehydrate_output_tuple(item: object) -> CropEngineOutput | None:
    if not isinstance(item, (list, tuple)) or len(item) != 4:
        return None
    crop, evidence, queries, candidates = item
    if not isinstance(crop, dict) or not isinstance(evidence, dict) or not isinstance(queries, list) or not isinstance(candidates, list):
        return None
    return (
        CropRecord(**crop),
        CropEvidence(**evidence),
        [SearchQuery(**query) for query in queries if isinstance(query, dict)],
        [Candidate(**candidate) for candidate in candidates if isinstance(candidate, dict)],
    )
