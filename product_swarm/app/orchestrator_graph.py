from __future__ import annotations

import time
from datetime import UTC, datetime
from pathlib import Path

from app.agent_contracts import AgentRequest, AgentResponse
from app.benchmarking import write_benchmark_summary
from app.browser_validation import write_browser_validation_summary
from app.config import Settings
from app.fusion import fuse_candidates
from app.fusion_explanation import write_fusion_explanation
from app.graph_state import SwarmGraphState, create_initial_state
from app.llm_router import LLMRouter
from app.logging_utils import JsonLogger
from app.main import (
    build_crop_payloads,
    build_job_runtime,
    build_top_products,
    close_job_runtime,
    enabled_engines,
    launch_browser_if_needed,
    open_job_runtime,
    run_crop_engines_batch,
)
from app.models import Candidate, CropEngineOutput, CropResult
from app.retrieval_funnel import write_retrieval_funnel_summary
from app.review_packets import create_review_packet
from app.scorer import score_candidate
from app.state_manager import persist_state, summarize_for_orchestrator
from app.token_budget import BudgetState, TokenBudgetManager

_GRAPH_RUNTIME_CACHE: dict[str, dict[str, object]] = {}


async def run_job_langgraph(image_path: Path, settings: Settings) -> dict[str, object]:
    graph = compile_swarm_graph(settings)
    state = create_initial_state(image_path=image_path, settings=settings)
    result = await graph.ainvoke(state)
    return result["final_result"]


def compile_swarm_graph(settings: Settings, *, checkpointer=None):
    try:
        from langgraph.graph import END, START, StateGraph
    except Exception as exc:
        raise RuntimeError("langgraph_not_installed") from exc

    graph = StateGraph(SwarmGraphState)
    graph.add_node("detect_crops", _detect_crops_node)
    graph.add_node("extract_evidence", _extract_evidence_node)
    graph.add_node("build_queries", _build_queries_node)
    graph.add_node("plan_engines", _plan_engines_node)
    graph.add_node("run_engine_batch", _run_engines_node)
    graph.add_node("gatekeeper_review", _gatekeeper_review_node)
    graph.add_node("dead_end_recovery", _dead_end_recovery_node)
    graph.add_node("fuse_candidates", _fuse_candidates_node)
    graph.add_node("emit_result", _emit_result_node)

    graph.add_conditional_edges(
        START,
        lambda state: state.get("next_node", "detect_crops"),
        {
            "detect_crops": "detect_crops",
            "extract_evidence": "extract_evidence",
            "build_queries": "build_queries",
            "plan_engines": "plan_engines",
            "run_engine_batch": "run_engine_batch",
            "gatekeeper_review": "gatekeeper_review",
            "dead_end_recovery": "dead_end_recovery",
            "fuse_candidates": "fuse_candidates",
            "emit_result": "emit_result",
        },
    )
    graph.add_edge("detect_crops", "extract_evidence")
    graph.add_edge("extract_evidence", "build_queries")
    graph.add_edge("build_queries", "plan_engines")
    graph.add_edge("plan_engines", "run_engine_batch")
    graph.add_conditional_edges(
        "run_engine_batch",
        _next_after_engine_batch,
        {
            "gatekeeper_review": "gatekeeper_review",
            "fuse_candidates": "fuse_candidates",
        },
    )
    graph.add_conditional_edges(
        "gatekeeper_review",
        _next_after_review,
        {
            "dead_end_recovery": "dead_end_recovery",
            "fuse_candidates": "fuse_candidates",
        },
    )
    graph.add_edge("dead_end_recovery", "run_engine_batch")
    graph.add_edge("fuse_candidates", "emit_result")
    graph.add_edge("emit_result", END)
    return graph.compile(checkpointer=checkpointer)


async def _detect_crops_node(state: SwarmGraphState) -> SwarmGraphState:
    started = time.perf_counter()
    runtime = await _ensure_runtime_state(state)
    crop_payloads, engines, browser = await build_crop_payloads(
        image_path=state["image_path"],
        settings=state["settings"],
        job_id=state["job_id"],
        persistence=runtime["persistence"],
        logger=runtime["logger"],
    )
    next_state: SwarmGraphState = _persist_completed_state(
        state={
        **state,
        "crop_payloads": crop_payloads,
        "crops": [crop for crop, _, _ in crop_payloads],
        "crop_ids": [crop.crop_id for crop, _, _ in crop_payloads],
        "crop_paths_by_id": {crop.crop_id: crop.image_path for crop, _, _ in crop_payloads},
        "engine_plan_by_crop": {crop.crop_id: [engine.name for engine in engines] for crop, _, _ in crop_payloads},
        "budget_state": BudgetState().as_dict(),
        },
        node_name="detect_crops",
        next_node="extract_evidence",
        started=started,
        detail={"crop_count": len(crop_payloads), "engine_count": len(engines)},
    )
    return next_state


async def _extract_evidence_node(state: SwarmGraphState) -> SwarmGraphState:
    started = time.perf_counter()
    await _ensure_runtime_state(state)
    evidence_by_crop = dict(state.get("evidence_by_crop", {}))
    for crop, evidence, _queries in state["crop_payloads"]:
        evidence_by_crop[crop.crop_id] = evidence.as_dict()
    next_state = _persist_completed_state(
        state={
        **state,
        "evidence_by_crop": evidence_by_crop,
        },
        node_name="extract_evidence",
        next_node="build_queries",
        started=started,
        detail={"evidence_count": len(evidence_by_crop)},
    )
    return next_state


async def _build_queries_node(state: SwarmGraphState) -> SwarmGraphState:
    started = time.perf_counter()
    await _ensure_runtime_state(state)
    query_sets_by_crop = dict(state.get("query_sets_by_crop", {}))
    for crop, _evidence, queries in state["crop_payloads"]:
        query_sets_by_crop[crop.crop_id] = [query.as_dict() for query in queries]
    next_state = _persist_completed_state(
        state={
        **state,
        "query_sets_by_crop": query_sets_by_crop,
        },
        node_name="build_queries",
        next_node="plan_engines",
        started=started,
        detail={"query_crop_count": len(query_sets_by_crop)},
    )
    return next_state


async def _plan_engines_node(state: SwarmGraphState) -> SwarmGraphState:
    started = time.perf_counter()
    runtime = await _ensure_runtime_state(state)
    budget_manager = TokenBudgetManager(state["settings"], BudgetState(**state.get("budget_state", {})))
    router = LLMRouter(state["settings"], budget_manager, logger=runtime["logger"])
    engine_plan_by_crop = dict(state.get("engine_plan_by_crop", {}))
    for crop_id in state["crop_ids"]:
        heuristic = AgentResponse(
            agent_name="orchestrator",
            status="ok",
            decision="run_all",
            summary="Running OCR first, then retail/browser engines unless a strong candidate exists.",
            structured_output={"engines": [engine.name for engine in runtime["engines"]]},
        )
        response = await router.run_async(
            AgentRequest(
                agent_name="orchestrator",
                objective="Choose engine ordering for one crop",
                context_summary=summarize_for_orchestrator(state),
                crop_id=crop_id,
                job_id=state["job_id"],
            ),
            system_prompt="Return JSON with keys decision, summary, engines.",
            heuristic_response=heuristic,
        )
        planned = response.structured_output.get("engines")
        if isinstance(planned, list) and planned:
            engine_plan_by_crop[crop_id] = [str(item) for item in planned]
        else:
            engine_plan_by_crop[crop_id] = [engine.name for engine in runtime["engines"]]
    next_state = _persist_completed_state(
        state={
        **state,
        "engine_plan_by_crop": engine_plan_by_crop,
        "budget_state": budget_manager.state.as_dict(),
        },
        node_name="plan_engines",
        next_node="run_engine_batch",
        started=started,
        detail={"planned_crops": len(engine_plan_by_crop)},
    )
    return next_state


async def _run_engines_node(state: SwarmGraphState) -> SwarmGraphState:
    started = time.perf_counter()
    runtime = await _ensure_runtime_state(state)
    outputs: list[CropEngineOutput] = await run_crop_engines_batch(
        job_id=state["job_id"],
        crop_payloads=state["crop_payloads"],
        engines=runtime["engines"],
        settings=state["settings"],
        persistence=runtime["persistence"],
        logger=runtime["logger"],
        browser=runtime["browser"],
    )
    candidates_by_crop = dict(state.get("candidates_by_crop", {}))
    engine_runs = list(state.get("engine_runs", []))
    dead_end_events = list(state.get("dead_end_events", []))
    ui_map_artifacts = dict(state.get("ui_map_artifacts", {}))
    for crop, _evidence, _queries, candidates in outputs:
        candidates_by_crop[crop.crop_id] = [candidate.as_dict() for candidate in candidates]
        for candidate in candidates:
            engine_runs.append({"crop_id": crop.crop_id, "engine": candidate.engine, "url": candidate.url, "score": candidate.raw_confidence})
            if candidate.raw.get("gatekeeper_reason"):
                dead_end_events.append(
                    {
                        "crop_id": crop.crop_id,
                        "engine": candidate.engine,
                        "url": candidate.url,
                        "reason": candidate.raw.get("gatekeeper_reason"),
                    }
                )
        ui_map_dir = state["job_dir"] / "artifacts" / crop.crop_id
        if ui_map_dir.exists():
            ui_map_artifacts[crop.crop_id] = [str(path) for path in sorted(ui_map_dir.rglob("*.json"))]
    next_state = _persist_completed_state(
        state={
        **state,
        "crop_outputs": outputs,
        "candidates_by_crop": candidates_by_crop,
        "engine_runs": engine_runs,
        "dead_end_events": dead_end_events,
        "ui_map_artifacts": ui_map_artifacts,
        },
        node_name="run_engine_batch",
        next_node="gatekeeper_review" if dead_end_events else "fuse_candidates",
        started=started,
        detail={"candidate_crops": len(candidates_by_crop), "dead_end_events": len(dead_end_events)},
    )
    return next_state


async def _gatekeeper_review_node(state: SwarmGraphState) -> SwarmGraphState:
    started = time.perf_counter()
    runtime = await _ensure_runtime_state(state)
    budget_manager = TokenBudgetManager(state["settings"], BudgetState(**state.get("budget_state", {})))
    router = LLMRouter(state["settings"], budget_manager, logger=runtime["logger"])
    review_packets = list(state.get("review_packets", []))
    review_actions = dict(state.get("review_actions", {}))
    for event in state.get("dead_end_events", []):
        crop_id = str(event.get("crop_id"))
        ui_map_candidates = state.get("ui_map_artifacts", {}).get(crop_id, [])
        packet_path = _create_and_log_review_packet(
            state=state,
            crop_id=crop_id,
            objective="Classify the page and decide click / parse / backtrack / skip.",
            ui_map_path=ui_map_candidates[0] if ui_map_candidates else None,
            evidence_summary=state.get("evidence_by_crop", {}).get(crop_id, {}),
            page_summary=event,
            resume_next_node_hint="dead_end_recovery",
        )
        review_packets.append(str(packet_path))
        heuristic = AgentResponse(
            agent_name="navigation_review",
            status="ok",
            decision="backtrack" if event.get("reason") == "authorization_or_bot_gate" else "skip",
            summary="Local heuristic review packet decision.",
            structured_output={"decision": "backtrack" if event.get("reason") == "authorization_or_bot_gate" else "skip"},
        )
        response = await router.run_async(
            AgentRequest(
                agent_name="navigation_review",
                objective="Choose a dead-end recovery action.",
                context_summary=str(event),
                crop_id=crop_id,
                job_id=state["job_id"],
                artifact_paths=[str(packet_path)],
                max_output_tokens=800,
            ),
            system_prompt="Return JSON with keys decision and summary.",
            heuristic_response=heuristic,
            page_key=str(event.get("url") or packet_path),
        )
        review_actions[crop_id] = response.as_dict()
    next_state = _persist_completed_state(
        state={
        **state,
        "review_packets": review_packets,
        "review_actions": review_actions,
        "budget_state": budget_manager.state.as_dict(),
        },
        node_name="gatekeeper_review",
        next_node="dead_end_recovery",
        started=started,
        detail={"packets": len(review_packets), "actions": len(review_actions)},
    )
    return next_state


async def _dead_end_recovery_node(state: SwarmGraphState) -> SwarmGraphState:
    started = time.perf_counter()
    await _ensure_runtime_state(state)
    retry_state = dict(state.get("retry_state", {}))
    remaining_events: list[dict[str, object]] = []
    for event in state.get("dead_end_events", []):
        crop_id = str(event.get("crop_id"))
        action = state.get("review_actions", {}).get(crop_id, {})
        decision = str(action.get("decision") or action.get("structured_output", {}).get("decision") or "skip")
        if decision == "backtrack":
            retry_state[crop_id] = retry_state.get(crop_id, 0) + 1
            if retry_state[crop_id] <= state["settings"].backtrack_limit:
                remaining_events.append(event)
    next_state = _persist_completed_state(
        state={
        **state,
        "retry_state": retry_state,
        "dead_end_events": remaining_events,
        },
        node_name="dead_end_recovery",
        next_node="run_engine_batch" if remaining_events else "fuse_candidates",
        started=started,
        detail={"remaining_events": len(remaining_events)},
    )
    return next_state


async def _fuse_candidates_node(state: SwarmGraphState) -> SwarmGraphState:
    started = time.perf_counter()
    await _ensure_runtime_state(state)
    all_candidates: list[Candidate] = []
    crop_results: list[CropResult] = []
    review_packets = list(state.get("review_packets", []))

    for crop, evidence, queries, candidates in state["crop_outputs"]:
        scored = [score_candidate(candidate, evidence, crop_path=crop.image_path) for candidate in candidates]
        fused = fuse_candidates(scored)
        if not fused:
            packet_path = _create_and_log_review_packet(
                state=state,
                crop_id=crop.crop_id,
                objective="Review unresolved crop and decide whether another engine pass is needed.",
                ui_map_path=None,
                evidence_summary=evidence.as_dict(),
                page_summary={"reason": "no_candidates"},
                resume_next_node_hint="fuse_candidates",
            )
            review_packets.append(str(packet_path))
        all_candidates.extend(fused)
        crop_results.append(_build_crop_result(crop, evidence, queries, fused))
    next_state = _persist_completed_state(
        state={
        **state,
        "all_candidates": all_candidates,
        "crop_results": crop_results,
        "top_products": build_top_products(all_candidates),
        "review_packets": review_packets,
        "fused_candidates": build_top_products(all_candidates),
        },
        node_name="fuse_candidates",
        next_node="emit_result",
        started=started,
        detail={"fused_count": len(all_candidates), "review_packets": len(review_packets)},
    )
    return next_state


async def _emit_result_node(state: SwarmGraphState) -> SwarmGraphState:
    started = time.perf_counter()
    runtime = await _ensure_runtime_state(state)
    _interrupt_for_review_packets(state)
    final = {
        "job_id": state["job_id"],
        "source_image": str(state["image_path"]),
        "num_crops": len(state["crops"]),
        "num_queries": sum(len(queries) for _, _, queries in state["crop_payloads"]),
        "num_engine_runs": len(state["crops"]) * len(runtime["engines"]),
        "num_candidates": len(state["all_candidates"]),
        "top_products": state["top_products"],
        "crop_results": [result.as_dict() for result in state["crop_results"]],
        "blocked_pages": state.get("dead_end_events", []),
        "review_packets": state.get("review_packets", []),
        "trace_log": state.get("trace_log", []),
        "budget_state": state.get("budget_state", {}),
    }
    runtime["logger"].log("result_write_start", job_id=state["job_id"], path=str(runtime["persistence"].job_dir / "final_result.json"))
    result_path = runtime["persistence"].write_result(final)
    runtime["logger"].log("result_write_success", job_id=state["job_id"], path=str(result_path))
    validation_path = write_browser_validation_summary(
        runtime["persistence"].job_dir,
        browser_validation_mode=state["settings"].browser_validation_mode,
    )
    funnel_path = write_retrieval_funnel_summary(runtime["persistence"].job_dir)
    fusion_path = write_fusion_explanation(runtime["persistence"].job_dir, state["all_candidates"])
    benchmark_path = write_benchmark_summary(runtime["persistence"].job_dir)
    runtime["logger"].log(
        "browser_validation_summary_written",
        job_id=state["job_id"],
        path=str(validation_path),
        browser_validation_mode=state["settings"].browser_validation_mode,
    )
    runtime["logger"].log("retrieval_funnel_summary_written", job_id=state["job_id"], path=str(funnel_path))
    runtime["logger"].log("fusion_explanation_written", job_id=state["job_id"], path=str(fusion_path))
    runtime["logger"].log("benchmark_summary_written", job_id=state["job_id"], path=str(benchmark_path))
    success = runtime["persistence"].finalize_job_success(
        job_id=state["job_id"],
        source_image=str(state["image_path"]),
        final_result_path=result_path,
        browser_validation_summary_path=validation_path,
    )
    runtime["logger"].log("terminal_status_update", job_id=state["job_id"], status="completed", completed_at=success["completed_at"])
    runtime["logger"].log(
        "job_completed_langgraph",
        job_id=state["job_id"],
        num_crops=len(state["crops"]),
        num_candidates=len(state["all_candidates"]),
        browser_validation_summary=str(validation_path),
        browser_validation_mode=state["settings"].browser_validation_mode,
    )
    final_state = _persist_completed_state(
        state={**state, "final_result": final},
        node_name="emit_result",
        next_node="emit_result",
        started=started,
        detail={"finalized": True, "review_packets": len(state.get("review_packets", []))},
    )
    await clear_runtime_cache(str(state["job_id"]))
    return final_state


async def _ensure_runtime_state(state: SwarmGraphState) -> dict[str, object]:
    if "job_id" not in state:
        runtime = build_job_runtime(image_path=state["image_path"], settings=state["settings"])
        state["job_id"] = runtime["job_id"]
        state["job_dir"] = runtime["job_dir"]
        state["checkpoint_db_path"] = str(state["settings"].langgraph_checkpoint_sqlite_path)
        runtime["engines"] = enabled_engines(state["settings"])
        runtime["browser"] = await launch_browser_if_needed(
            engines=runtime["engines"],
            settings=state["settings"],
            logger=runtime["logger"],
            job_id=str(runtime["job_id"]),
            job_dir=Path(runtime["job_dir"]),
        )
        _GRAPH_RUNTIME_CACHE[str(runtime["job_id"])] = runtime
        return runtime

    job_id = str(state["job_id"])
    cached = _GRAPH_RUNTIME_CACHE.get(job_id)
    if cached is not None:
        return cached

    runtime = open_job_runtime(
        job_id=job_id,
        source_image=str(state.get("source_image") or state["image_path"]),
        settings=state["settings"],
        job_dir=Path(state["job_dir"]) if not isinstance(state["job_dir"], Path) else state["job_dir"],
    )
    runtime["engines"] = enabled_engines(state["settings"])
    runtime["browser"] = await launch_browser_if_needed(
        engines=runtime["engines"],
        settings=state["settings"],
        logger=runtime["logger"],
        job_id=job_id,
        job_dir=Path(runtime["job_dir"]),
    )
    _GRAPH_RUNTIME_CACHE[job_id] = runtime
    return runtime


async def seed_runtime_cache(runtime: dict[str, object], settings: Settings) -> None:
    runtime["engines"] = enabled_engines(settings)
    runtime["browser"] = await launch_browser_if_needed(
        engines=runtime["engines"],
        settings=settings,
        logger=runtime["logger"],
        job_id=str(runtime["job_id"]),
        job_dir=Path(runtime["job_dir"]),
    )
    _GRAPH_RUNTIME_CACHE[str(runtime["job_id"])] = runtime


async def clear_runtime_cache(job_id: str) -> None:
    runtime = _GRAPH_RUNTIME_CACHE.pop(str(job_id), None)
    if runtime is None:
        return
    await close_job_runtime(connection=runtime["connection"], browser=runtime.get("browser"))


def _next_after_engine_batch(state: SwarmGraphState) -> str:
    return "gatekeeper_review" if state.get("dead_end_events") else "fuse_candidates"


def _next_after_review(state: SwarmGraphState) -> str:
    return "dead_end_recovery" if state.get("dead_end_events") else "fuse_candidates"


def _complete_node(
    *,
    state: SwarmGraphState,
    node_name: str,
    next_node: str,
    started: float,
    detail: dict[str, object] | None = None,
) -> SwarmGraphState:
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
    completed_at = datetime.now(UTC).isoformat()
    transition = {
        "from": node_name,
        "to": next_node,
        "elapsed_ms": elapsed_ms,
        "completed_at": completed_at,
        **(detail or {}),
    }
    logger = _state_logger(state)
    if logger is not None:
        logger.log(
            "graph_transition",
            node=node_name,
            next_node=next_node,
            elapsed_ms=elapsed_ms,
            completed_at=completed_at,
            **(detail or {}),
        )
    return {
        **state,
        "current_node": node_name,
        "next_node": next_node,
        "trace_log": state.get("trace_log", [])
        + [{"node": node_name, "next_node": next_node, "elapsed_ms": elapsed_ms, "completed_at": completed_at, **(detail or {})}],
        "transition_log": state.get("transition_log", []) + [transition],
        "node_timings": state.get("node_timings", []) + [{"node": node_name, "elapsed_ms": elapsed_ms, "completed_at": completed_at}],
    }


def _persist_completed_state(
    *,
    state: SwarmGraphState,
    node_name: str,
    next_node: str,
    started: float,
    detail: dict[str, object] | None = None,
) -> SwarmGraphState:
    completed = _complete_node(
        state=state,
        node_name=node_name,
        next_node=next_node,
        started=started,
        detail=detail,
    )
    persist_state(completed["job_dir"], completed)
    logger = _state_logger(completed)
    if logger is not None:
        logger.log(
            "graph_state_persisted",
            node=node_name,
            next_node=next_node,
            state_summary_path=str(completed["job_dir"] / "state_summary.json"),
            state_resume_path=str(completed["job_dir"] / "state_resume.json"),
        )
    return completed


def _create_and_log_review_packet(
    *,
    state: SwarmGraphState,
    crop_id: str,
    objective: str,
    ui_map_path: str | None,
    evidence_summary: dict[str, object],
    page_summary: dict[str, object],
    resume_next_node_hint: str,
) -> Path:
    packet_path = create_review_packet(
        job_dir=state["job_dir"],
        job_id=state["job_id"],
        crop_id=crop_id,
        objective=objective,
        ui_map_path=ui_map_path,
        evidence_summary=evidence_summary,
        page_summary=page_summary,
    )
    logger = _state_logger(state)
    if logger is not None:
        logger.log(
            "review_packet_created",
            packet_id=packet_path.stem,
            crop_id=crop_id,
            creation_reason=page_summary.get("reason"),
            packet_path=str(packet_path),
            resume_next_node_hint=resume_next_node_hint,
        )
    return packet_path


def _state_logger(state: SwarmGraphState):
    job_id = state.get("job_id")
    if isinstance(job_id, str):
        runtime = _GRAPH_RUNTIME_CACHE.get(job_id)
        if runtime is not None:
            return runtime.get("logger")
    job_dir = state.get("job_dir")
    if job_dir is None:
        return None
    resolved = Path(job_dir) if not isinstance(job_dir, Path) else job_dir
    return JsonLogger(resolved / "logs" / "job.jsonl")


def _build_crop_result(crop, evidence, queries, candidates: list[Candidate]) -> CropResult:
    best_candidate = candidates[0] if candidates else None
    return CropResult(
        crop=crop.as_dict(),
        evidence=evidence.as_dict(),
        queries=[query.as_dict() for query in queries],
        candidates=[candidate.as_dict() for candidate in candidates],
        best_candidate=best_candidate.as_dict() if best_candidate is not None else None,
    )


def _interrupt_for_review_packets(state: SwarmGraphState) -> None:
    if not state["settings"].langgraph_interrupt_on_review or not state.get("review_packets"):
        return
    try:
        from langgraph.types import interrupt

        interrupt({"review_packets": state.get("review_packets", [])})
    except Exception:
        return
