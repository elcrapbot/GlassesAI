from __future__ import annotations

import time

from app.agent_contracts import AgentRequest, AgentResponse
from app.config import Settings
from app.logging_utils import JsonLogger
from app.openrouter_client import OpenRouterClient, candidate_models
from app.token_budget import TokenBudgetManager

AGENT_TO_POLICY = {
    "orchestrator": "orchestrator_policy",
    "evidence": "evidence_policy",
    "query": "query_policy",
    "fusion": "fusion_policy",
    "navigation_review": "nav_review_policy",
    "code_patch": "code_patch_policy",
    "code_review": "code_review_policy",
}


class LLMRouter:
    def __init__(self, settings: Settings, budget_manager: TokenBudgetManager, logger: JsonLogger | None = None) -> None:
        self._settings = settings
        self._budget_manager = budget_manager
        self._logger = logger
        self._client = OpenRouterClient(settings)

    def run(self, request: AgentRequest, *, system_prompt: str, heuristic_response: AgentResponse, page_key: str | None = None) -> AgentResponse:
        return self._run_internal(
            request=request,
            system_prompt=system_prompt,
            heuristic_response=heuristic_response,
            page_key=page_key,
        )

    async def run_async(
        self,
        request: AgentRequest,
        *,
        system_prompt: str,
        heuristic_response: AgentResponse,
        page_key: str | None = None,
    ) -> AgentResponse:
        return await self._run_internal_async(
            request=request,
            system_prompt=system_prompt,
            heuristic_response=heuristic_response,
            page_key=page_key,
        )

    def _common_preflight(
        self,
        *,
        request: AgentRequest,
        heuristic_response: AgentResponse,
        page_key: str | None,
    ) -> tuple[AgentResponse | None, object | None, tuple[str, ...] | None]:
        allowed, reason = self._budget_manager.allow_call(
            agent_name=request.agent_name,
            crop_id=request.crop_id,
            page_key=page_key,
        )
        if not allowed:
            self._log_decision(request=request, mode="heuristic", reason=reason, model=None, fallback_used=False, retry_count=0)
            heuristic_response.summary = f"{heuristic_response.summary} [{reason}]".strip()
            return heuristic_response, None, None
        if not self._settings.enable_openrouter:
            self._budget_manager.record_downgrade(agent_name=request.agent_name, reason="openrouter_disabled", crop_id=request.crop_id, page_key=page_key)
            self._log_decision(request=request, mode="heuristic", reason="openrouter_disabled", model=None, fallback_used=False, retry_count=0)
            heuristic_response.summary = f"{heuristic_response.summary} [openrouter_disabled]".strip()
            return heuristic_response, None, None
        if not self._settings.openrouter_api_key:
            self._budget_manager.record_downgrade(agent_name=request.agent_name, reason="missing_api_key", crop_id=request.crop_id, page_key=page_key)
            self._log_decision(request=request, mode="heuristic", reason="missing_api_key", model=None, fallback_used=False, retry_count=0)
            heuristic_response.summary = f"{heuristic_response.summary} [missing_api_key]".strip()
            return heuristic_response, None, None

        policy_name = AGENT_TO_POLICY.get(request.agent_name)
        if not policy_name:
            self._budget_manager.record_downgrade(agent_name=request.agent_name, reason="unknown_agent_policy", crop_id=request.crop_id, page_key=page_key)
            self._log_decision(request=request, mode="heuristic", reason="unknown_agent_policy", model=None, fallback_used=False, retry_count=0)
            return heuristic_response, None, None
        policy = getattr(self._settings, policy_name)
        models = candidate_models(policy)
        if not models:
            self._budget_manager.record_downgrade(agent_name=request.agent_name, reason="invalid_model_policy", crop_id=request.crop_id, page_key=page_key)
            self._log_decision(
                request=request,
                mode="heuristic",
                reason="invalid_model_policy",
                model=None,
                fallback_used=False,
                retry_count=0,
                provider_sort=policy.provider_sort,
                timeout_seconds=self._settings.openrouter_timeout_seconds,
                max_output_tokens=request.max_output_tokens,
            )
            heuristic_response.summary = f"{heuristic_response.summary} [invalid_model_policy]".strip()
            return heuristic_response, None, None
        self._budget_manager.record_call(
            agent_name=request.agent_name,
            crop_id=request.crop_id,
            page_key=page_key,
        )
        return None, policy, models

    def _run_internal(
        self,
        *,
        request: AgentRequest,
        system_prompt: str,
        heuristic_response: AgentResponse,
        page_key: str | None,
    ) -> AgentResponse:
        preflight_response, policy, models = self._common_preflight(
            request=request,
            heuristic_response=heuristic_response,
            page_key=page_key,
        )
        if preflight_response is not None:
            return preflight_response
        assert policy is not None
        assert models is not None
        started = time.perf_counter()
        self._log_call_started(request=request, model=models[0], provider_sort=policy.provider_sort, max_output_tokens=request.max_output_tokens)
        try:
            parsed, meta = self._client.chat_json(
                agent_name=request.agent_name,
                system_prompt=system_prompt,
                user_prompt=request.context_summary,
                policy=policy,
                max_output_tokens=request.max_output_tokens,
            )
        except Exception as exc:
            duration_ms = round((time.perf_counter() - started) * 1000.0, 3)
            self._budget_manager.record_downgrade(agent_name=request.agent_name, reason=f"client_error:{type(exc).__name__}", crop_id=request.crop_id, page_key=page_key)
            self._log_call_finished(
                request=request,
                model=models[0],
                fallback_used=False,
                retry_count=0,
                duration_ms=duration_ms,
                outcome="error",
                error_type=type(exc).__name__,
                provider_sort=policy.provider_sort,
                timeout_seconds=self._settings.openrouter_timeout_seconds,
                max_output_tokens=request.max_output_tokens,
            )
            self._log_decision(
                request=request,
                mode="heuristic",
                reason=f"client_error:{type(exc).__name__}",
                model=models[0],
                fallback_used=False,
                retry_count=0,
                provider_sort=policy.provider_sort,
                timeout_seconds=self._settings.openrouter_timeout_seconds,
                max_output_tokens=request.max_output_tokens,
            )
            heuristic_response.summary = f"{heuristic_response.summary} [fallback:{type(exc).__name__}]"
            return heuristic_response
        duration_ms = round((time.perf_counter() - started) * 1000.0, 3)
        self._log_call_finished(
            request=request,
            model=str(meta.get("model") or models[0]),
            fallback_used=bool(meta.get("fallback_used")),
            retry_count=int(meta.get("retry_count") or 0),
            duration_ms=duration_ms,
            outcome="ok",
            error_type="",
            provider_sort=str(meta.get("provider_sort") or policy.provider_sort),
            timeout_seconds=int(meta.get("timeout_seconds") or self._settings.openrouter_timeout_seconds),
            max_output_tokens=int(meta.get("max_output_tokens") or request.max_output_tokens),
        )
        self._log_decision(
            request=request,
            mode="llm",
            reason="ok",
            model=str(meta.get("model") or ""),
            fallback_used=bool(meta.get("fallback_used")),
            retry_count=int(meta.get("retry_count") or 0),
            attempts=meta.get("attempts"),
            provider_sort=str(meta.get("provider_sort") or policy.provider_sort),
            timeout_seconds=int(meta.get("timeout_seconds") or self._settings.openrouter_timeout_seconds),
            max_output_tokens=int(meta.get("max_output_tokens") or request.max_output_tokens),
        )
        return AgentResponse(
            agent_name=request.agent_name,
            status="ok",
            decision=str(parsed.get("decision") or heuristic_response.decision),
            summary=str(parsed.get("summary") or heuristic_response.summary),
            structured_output=parsed,
            model_used=str(meta.get("model") or ""),
            fallback_used=bool(meta.get("fallback_used")),
        )

    async def _run_internal_async(
        self,
        *,
        request: AgentRequest,
        system_prompt: str,
        heuristic_response: AgentResponse,
        page_key: str | None,
    ) -> AgentResponse:
        preflight_response, policy, models = self._common_preflight(
            request=request,
            heuristic_response=heuristic_response,
            page_key=page_key,
        )
        if preflight_response is not None:
            return preflight_response
        assert policy is not None
        assert models is not None
        started = time.perf_counter()
        self._log_call_started(request=request, model=models[0], provider_sort=policy.provider_sort, max_output_tokens=request.max_output_tokens)
        try:
            parsed, meta = await self._client.chat_json_async(
                agent_name=request.agent_name,
                system_prompt=system_prompt,
                user_prompt=request.context_summary,
                policy=policy,
                max_output_tokens=request.max_output_tokens,
            )
        except Exception as exc:
            duration_ms = round((time.perf_counter() - started) * 1000.0, 3)
            self._budget_manager.record_downgrade(agent_name=request.agent_name, reason=f"client_error:{type(exc).__name__}", crop_id=request.crop_id, page_key=page_key)
            self._log_call_finished(
                request=request,
                model=models[0],
                fallback_used=False,
                retry_count=0,
                duration_ms=duration_ms,
                outcome="error",
                error_type=type(exc).__name__,
                provider_sort=policy.provider_sort,
                timeout_seconds=self._settings.openrouter_timeout_seconds,
                max_output_tokens=request.max_output_tokens,
            )
            self._log_decision(
                request=request,
                mode="heuristic",
                reason=f"client_error:{type(exc).__name__}",
                model=models[0],
                fallback_used=False,
                retry_count=0,
                provider_sort=policy.provider_sort,
                timeout_seconds=self._settings.openrouter_timeout_seconds,
                max_output_tokens=request.max_output_tokens,
            )
            heuristic_response.summary = f"{heuristic_response.summary} [fallback:{type(exc).__name__}]"
            return heuristic_response
        duration_ms = round((time.perf_counter() - started) * 1000.0, 3)
        self._log_call_finished(
            request=request,
            model=str(meta.get("model") or models[0]),
            fallback_used=bool(meta.get("fallback_used")),
            retry_count=int(meta.get("retry_count") or 0),
            duration_ms=duration_ms,
            outcome="ok",
            error_type="",
            provider_sort=str(meta.get("provider_sort") or policy.provider_sort),
            timeout_seconds=int(meta.get("timeout_seconds") or self._settings.openrouter_timeout_seconds),
            max_output_tokens=int(meta.get("max_output_tokens") or request.max_output_tokens),
        )
        self._log_decision(
            request=request,
            mode="llm",
            reason="ok",
            model=str(meta.get("model") or ""),
            fallback_used=bool(meta.get("fallback_used")),
            retry_count=int(meta.get("retry_count") or 0),
            attempts=meta.get("attempts"),
            provider_sort=str(meta.get("provider_sort") or policy.provider_sort),
            timeout_seconds=int(meta.get("timeout_seconds") or self._settings.openrouter_timeout_seconds),
            max_output_tokens=int(meta.get("max_output_tokens") or request.max_output_tokens),
        )
        return AgentResponse(
            agent_name=request.agent_name,
            status="ok",
            decision=str(parsed.get("decision") or heuristic_response.decision),
            summary=str(parsed.get("summary") or heuristic_response.summary),
            structured_output=parsed,
            model_used=str(meta.get("model") or ""),
            fallback_used=bool(meta.get("fallback_used")),
        )

    def _log_decision(
        self,
        *,
        request: AgentRequest,
        mode: str,
        reason: str,
        model: str | None,
        fallback_used: bool,
        retry_count: int,
        attempts: object | None = None,
        provider_sort: str | None = None,
        timeout_seconds: int | None = None,
        max_output_tokens: int | None = None,
    ) -> None:
        if self._logger is None:
            return
        self._logger.log(
            "llm_router_decision",
            agent_name=request.agent_name,
            crop_id=request.crop_id,
            job_id=request.job_id,
            mode=mode,
            reason=reason,
            model=model or "",
            fallback_used=fallback_used,
            retry_count=retry_count,
            provider_sort=provider_sort or "",
            timeout_seconds=timeout_seconds or 0,
            max_output_tokens=max_output_tokens or request.max_output_tokens,
            attempts=attempts or [],
        )

    def _log_call_started(
        self,
        *,
        request: AgentRequest,
        model: str,
        provider_sort: str,
        max_output_tokens: int,
    ) -> None:
        if self._logger is None:
            return
        self._logger.log(
            "llm_call_started",
            agent_name=request.agent_name,
            crop_id=request.crop_id,
            job_id=request.job_id,
            model=model,
            provider_sort=provider_sort,
            timeout_seconds=self._settings.openrouter_timeout_seconds,
            max_output_tokens=max_output_tokens,
        )

    def _log_call_finished(
        self,
        *,
        request: AgentRequest,
        model: str,
        fallback_used: bool,
        retry_count: int,
        duration_ms: float,
        outcome: str,
        error_type: str,
        provider_sort: str,
        timeout_seconds: int,
        max_output_tokens: int,
    ) -> None:
        if self._logger is None:
            return
        self._logger.log(
            "llm_call_finished",
            agent_name=request.agent_name,
            crop_id=request.crop_id,
            job_id=request.job_id,
            model=model,
            fallback_used=fallback_used,
            retry_count=retry_count,
            duration_ms=duration_ms,
            outcome=outcome,
            error_type=error_type,
            provider_sort=provider_sort,
            timeout_seconds=timeout_seconds,
            max_output_tokens=max_output_tokens,
        )
