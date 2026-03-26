from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import pytest
from app.agent_contracts import AgentRequest, AgentResponse
from app.config import ModelPolicy, Settings
from app.llm_router import LLMRouter
from app.logging_utils import JsonLogger
from app.openrouter_client import OpenRouterClient, _candidate_models
from app.token_budget import TokenBudgetManager


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def test_budget_exhaustion_downgrades_to_heuristic(tmp_path: Path) -> None:
    settings = Settings(enable_openrouter=True, openrouter_api_key="test-key", max_llm_calls_per_job=0)
    logger = JsonLogger(tmp_path / "job.jsonl")
    router = LLMRouter(settings, TokenBudgetManager(settings), logger=logger)
    response = router.run(
        AgentRequest(agent_name="orchestrator", objective="route", context_summary="{}", job_id="job-1"),
        system_prompt="Return JSON.",
        heuristic_response=AgentResponse(agent_name="orchestrator", status="ok", decision="run_all", summary="heuristic path"),
    )
    assert response.decision == "run_all"
    assert "job_budget_exhausted" in response.summary
    assert "llm_router_decision" in (tmp_path / "job.jsonl").read_text(encoding="utf-8")


def test_missing_api_key_downgrades_cleanly(tmp_path: Path) -> None:
    settings = Settings(enable_openrouter=True, openrouter_api_key="")
    logger = JsonLogger(tmp_path / "job.jsonl")
    router = LLMRouter(settings, TokenBudgetManager(settings), logger=logger)
    response = router.run(
        AgentRequest(agent_name="query", objective="query", context_summary="{}", crop_id="crop-1"),
        system_prompt="Return JSON.",
        heuristic_response=AgentResponse(agent_name="query", status="ok", decision="skip", summary="heuristic query"),
    )
    assert "missing_api_key" in response.summary
    logged = (tmp_path / "job.jsonl").read_text(encoding="utf-8")
    assert "missing_api_key" in logged


def test_crop_budget_exhaustion_downgrades_to_heuristic(tmp_path: Path) -> None:
    settings = Settings(enable_openrouter=True, openrouter_api_key="test-key", max_llm_calls_per_crop=0)
    logger = JsonLogger(tmp_path / "job.jsonl")
    router = LLMRouter(settings, TokenBudgetManager(settings), logger=logger)
    response = router.run(
        AgentRequest(agent_name="query", objective="query", context_summary="{}", crop_id="crop-1"),
        system_prompt="Return JSON.",
        heuristic_response=AgentResponse(agent_name="query", status="ok", decision="skip", summary="heuristic query"),
    )
    assert "crop_budget_exhausted" in response.summary
    assert "crop_budget_exhausted" in (tmp_path / "job.jsonl").read_text(encoding="utf-8")


def test_page_budget_exhaustion_downgrades_to_heuristic(tmp_path: Path) -> None:
    settings = Settings(enable_openrouter=True, openrouter_api_key="test-key", max_review_calls_per_page=0)
    logger = JsonLogger(tmp_path / "job.jsonl")
    router = LLMRouter(settings, TokenBudgetManager(settings), logger=logger)
    response = router.run(
        AgentRequest(agent_name="navigation_review", objective="review", context_summary="{}", crop_id="crop-1"),
        system_prompt="Return JSON.",
        heuristic_response=AgentResponse(agent_name="navigation_review", status="ok", decision="skip", summary="heuristic review"),
        page_key="https://example.invalid/page",
    )
    assert "page_budget_exhausted" in response.summary
    assert "page_budget_exhausted" in (tmp_path / "job.jsonl").read_text(encoding="utf-8")


def test_fallback_selection_uses_second_model(tmp_path: Path, monkeypatch) -> None:
    settings = Settings(enable_openrouter=True, openrouter_api_key="key")
    logger = JsonLogger(tmp_path / "job.jsonl")
    router = LLMRouter(settings, TokenBudgetManager(settings), logger=logger)

    def fake_chat_json(*, agent_name, system_prompt, user_prompt, policy, max_output_tokens):
        del agent_name, system_prompt, user_prompt, policy, max_output_tokens
        return {"decision": "llm", "summary": "from fallback"}, {"model": "openrouter/free", "fallback_used": True, "retry_count": 1, "attempts": [{"model": "bad-model", "retry_index": 0, "status": "error"}]}

    monkeypatch.setattr(router._client, "chat_json", fake_chat_json)
    response = router.run(
        AgentRequest(agent_name="fusion", objective="fuse", context_summary="{}", crop_id="crop-1"),
        system_prompt="Return JSON.",
        heuristic_response=AgentResponse(agent_name="fusion", status="ok", decision="heuristic", summary="heuristic"),
    )
    assert response.decision == "llm"
    assert response.fallback_used is True
    logged = (tmp_path / "job.jsonl").read_text(encoding="utf-8")
    assert '"fallback_used": true' in logged
    assert '"model": "openrouter/free"' in logged
    assert '"retry_count": 1' in logged
    assert '"provider_sort": "latency"' in logged
    assert '"max_output_tokens": 1000' in logged


def test_invalid_model_policy_is_rejected() -> None:
    assert _candidate_models(ModelPolicy(model=" ", fallback_models=(), provider_sort="latency")) == ()


def test_invalid_model_policy_downgrades_cleanly(tmp_path: Path) -> None:
    settings = Settings(
        enable_openrouter=True,
        openrouter_api_key="key",
        orchestrator_policy=ModelPolicy(model=" ", fallback_models=(), provider_sort="latency"),
    )
    logger = JsonLogger(tmp_path / "job.jsonl")
    router = LLMRouter(settings, TokenBudgetManager(settings), logger=logger)
    response = router.run(
        AgentRequest(agent_name="orchestrator", objective="route", context_summary="{}", job_id="job-1"),
        system_prompt="Return JSON.",
        heuristic_response=AgentResponse(agent_name="orchestrator", status="ok", decision="run_all", summary="heuristic path"),
    )
    assert "invalid_model_policy" in response.summary
    logged = (tmp_path / "job.jsonl").read_text(encoding="utf-8")
    assert "invalid_model_policy" in logged


def test_failed_remote_attempt_still_consumes_budget(tmp_path: Path, monkeypatch) -> None:
    settings = Settings(enable_openrouter=True, openrouter_api_key="key", max_llm_calls_per_job=1)
    logger = JsonLogger(tmp_path / "job.jsonl")
    budget = TokenBudgetManager(settings)
    router = LLMRouter(settings, budget, logger=logger)

    def fake_chat_json(*, agent_name, system_prompt, user_prompt, policy, max_output_tokens):
        del agent_name, system_prompt, user_prompt, policy, max_output_tokens
        raise RuntimeError("boom")

    monkeypatch.setattr(router._client, "chat_json", fake_chat_json)

    first = router.run(
        AgentRequest(agent_name="orchestrator", objective="route", context_summary="{}", job_id="job-1"),
        system_prompt="Return JSON.",
        heuristic_response=AgentResponse(agent_name="orchestrator", status="ok", decision="run_all", summary="heuristic path"),
    )
    second = router.run(
        AgentRequest(agent_name="orchestrator", objective="route", context_summary="{}", job_id="job-1"),
        system_prompt="Return JSON.",
        heuristic_response=AgentResponse(agent_name="orchestrator", status="ok", decision="run_all", summary="heuristic path"),
    )

    assert "fallback:RuntimeError" in first.summary
    assert "job_budget_exhausted" in second.summary
    assert budget.state.total_calls == 1


def test_openrouter_client_reports_retry_then_success(monkeypatch) -> None:
    settings = Settings(enable_openrouter=True, openrouter_api_key="key", openrouter_max_retries=1, openrouter_retry_backoff_seconds=0.0)
    client = OpenRouterClient(settings)
    calls: list[str] = []

    def fake_send_request(*, model, policy, system_prompt, user_prompt, max_output_tokens):
        del policy, system_prompt, user_prompt, max_output_tokens
        calls.append(model)
        if len(calls) == 1:
            raise RuntimeError("boom")
        return {"content": json.dumps({"decision": "ok", "summary": "retry success"}), "usage": {"total_tokens": 5}}

    monkeypatch.setattr(client, "_send_request", fake_send_request)
    parsed, meta = client.chat_json(
        agent_name="orchestrator",
        system_prompt="Return JSON.",
        user_prompt="{}",
        policy=ModelPolicy(model="openrouter/free", fallback_models=("backup/free",), provider_sort="latency"),
        max_output_tokens=100,
    )
    assert parsed["decision"] == "ok"
    assert meta["model"] == "openrouter/free"
    assert meta["retry_count"] == 1
    assert meta["timeout_seconds"] == settings.openrouter_timeout_seconds
    assert meta["max_output_tokens"] == 100
    assert calls == ["openrouter/free", "openrouter/free"]


@pytest.mark.anyio
async def test_router_run_async_allows_other_coroutines_to_progress(tmp_path: Path, monkeypatch) -> None:
    settings = Settings(enable_openrouter=True, openrouter_api_key="key")
    logger = JsonLogger(tmp_path / "job.jsonl")
    router = LLMRouter(settings, TokenBudgetManager(settings), logger=logger)

    async def fake_chat_json_async(*, agent_name, system_prompt, user_prompt, policy, max_output_tokens):
        del agent_name, system_prompt, user_prompt, policy, max_output_tokens
        await asyncio.sleep(0.2)
        return {"decision": "ok", "summary": "done"}, {"model": "openrouter/free", "fallback_used": False, "retry_count": 0}

    monkeypatch.setattr(router._client, "chat_json_async", fake_chat_json_async)

    async def ticker() -> int:
        ticks = 0
        started = time.perf_counter()
        while time.perf_counter() - started < 0.16:
            ticks += 1
            await asyncio.sleep(0.02)
        return ticks

    response, ticks = await asyncio.gather(
        router.run_async(
            AgentRequest(agent_name="orchestrator", objective="route", context_summary="{}", job_id="job-1"),
            system_prompt="Return JSON.",
            heuristic_response=AgentResponse(agent_name="orchestrator", status="ok", decision="run_all", summary="heuristic path"),
        ),
        ticker(),
    )
    assert response.decision == "ok"
    assert ticks >= 3


@pytest.mark.anyio
async def test_router_run_async_fallback_logging_and_timeout_error(tmp_path: Path, monkeypatch) -> None:
    settings = Settings(enable_openrouter=True, openrouter_api_key="key")
    logger = JsonLogger(tmp_path / "job.jsonl")
    router = LLMRouter(settings, TokenBudgetManager(settings), logger=logger)

    async def fake_chat_json_async(*, agent_name, system_prompt, user_prompt, policy, max_output_tokens):
        del agent_name, system_prompt, user_prompt, policy, max_output_tokens
        await asyncio.sleep(0)
        raise TimeoutError("timeout")

    monkeypatch.setattr(router._client, "chat_json_async", fake_chat_json_async)

    response = await router.run_async(
        AgentRequest(agent_name="query", objective="query", context_summary="{}", crop_id="crop-1", job_id="job-1"),
        system_prompt="Return JSON.",
        heuristic_response=AgentResponse(agent_name="query", status="ok", decision="skip", summary="heuristic query"),
    )
    assert "fallback:TimeoutError" in response.summary
    logged = (tmp_path / "job.jsonl").read_text(encoding="utf-8")
    assert "llm_call_started" in logged
    assert "llm_call_finished" in logged
    assert '"outcome": "error"' in logged


@pytest.mark.anyio
async def test_router_run_async_uses_fallback_model_and_records_duration(tmp_path: Path, monkeypatch) -> None:
    settings = Settings(enable_openrouter=True, openrouter_api_key="key")
    logger = JsonLogger(tmp_path / "job.jsonl")
    router = LLMRouter(settings, TokenBudgetManager(settings), logger=logger)

    async def fake_chat_json_async(*, agent_name, system_prompt, user_prompt, policy, max_output_tokens):
        del agent_name, system_prompt, user_prompt, policy, max_output_tokens
        await asyncio.sleep(0)
        return {"decision": "llm", "summary": "from fallback"}, {
            "model": "openrouter/free",
            "fallback_used": True,
            "retry_count": 1,
            "attempts": [{"model": "bad-model", "retry_index": 0, "status": "error"}],
            "provider_sort": "latency",
            "timeout_seconds": settings.openrouter_timeout_seconds,
            "max_output_tokens": 1000,
        }

    monkeypatch.setattr(router._client, "chat_json_async", fake_chat_json_async)
    response = await router.run_async(
        AgentRequest(agent_name="fusion", objective="fuse", context_summary="{}", crop_id="crop-1", job_id="job-1"),
        system_prompt="Return JSON.",
        heuristic_response=AgentResponse(agent_name="fusion", status="ok", decision="heuristic", summary="heuristic"),
    )
    assert response.decision == "llm"
    assert response.fallback_used is True
    logged = (tmp_path / "job.jsonl").read_text(encoding="utf-8")
    assert "llm_call_started" in logged
    assert "llm_call_finished" in logged
    assert '"fallback_used": true' in logged
    assert '"duration_ms":' in logged


@pytest.mark.anyio
async def test_router_run_async_failed_attempt_still_consumes_budget(tmp_path: Path, monkeypatch) -> None:
    settings = Settings(enable_openrouter=True, openrouter_api_key="key", max_llm_calls_per_job=1)
    logger = JsonLogger(tmp_path / "job.jsonl")
    budget = TokenBudgetManager(settings)
    router = LLMRouter(settings, budget, logger=logger)

    async def fake_chat_json_async(*, agent_name, system_prompt, user_prompt, policy, max_output_tokens):
        del agent_name, system_prompt, user_prompt, policy, max_output_tokens
        await asyncio.sleep(0)
        raise RuntimeError("boom")

    monkeypatch.setattr(router._client, "chat_json_async", fake_chat_json_async)

    first = await router.run_async(
        AgentRequest(agent_name="orchestrator", objective="route", context_summary="{}", job_id="job-1"),
        system_prompt="Return JSON.",
        heuristic_response=AgentResponse(agent_name="orchestrator", status="ok", decision="run_all", summary="heuristic path"),
    )
    second = await router.run_async(
        AgentRequest(agent_name="orchestrator", objective="route", context_summary="{}", job_id="job-1"),
        system_prompt="Return JSON.",
        heuristic_response=AgentResponse(agent_name="orchestrator", status="ok", decision="run_all", summary="heuristic path"),
    )

    assert "fallback:RuntimeError" in first.summary
    assert "job_budget_exhausted" in second.summary
    assert budget.state.total_calls == 1


@pytest.mark.anyio
async def test_openrouter_async_chat_json_preserves_retry_behavior(monkeypatch) -> None:
    settings = Settings(enable_openrouter=True, openrouter_api_key="key", openrouter_max_retries=1, openrouter_retry_backoff_seconds=0.0)
    client = OpenRouterClient(settings)
    calls: list[str] = []

    async def fake_send_request_async(*, model, policy, system_prompt, user_prompt, max_output_tokens):
        del policy, system_prompt, user_prompt, max_output_tokens
        calls.append(model)
        if len(calls) == 1:
            raise TimeoutError("slow")
        return {"content": json.dumps({"decision": "ok", "summary": "retry success"}), "usage": {"total_tokens": 5}}

    monkeypatch.setattr(client, "_send_request_async", fake_send_request_async)
    parsed, meta = await client.chat_json_async(
        agent_name="orchestrator",
        system_prompt="Return JSON.",
        user_prompt="{}",
        policy=ModelPolicy(model="openrouter/free", fallback_models=("backup/free",), provider_sort="latency"),
        max_output_tokens=100,
    )
    assert parsed["decision"] == "ok"
    assert meta["retry_count"] == 1
    assert calls == ["openrouter/free", "openrouter/free"]
