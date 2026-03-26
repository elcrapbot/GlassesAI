from __future__ import annotations

import asyncio
import json
import time

import httpx
import requests

from app.config import ModelPolicy, Settings


class OpenRouterClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def chat_json(
        self,
        *,
        agent_name: str,
        system_prompt: str,
        user_prompt: str,
        policy: ModelPolicy,
        max_output_tokens: int,
    ) -> tuple[dict[str, object], dict[str, object]]:
        models = _candidate_models(policy)
        if not models:
            raise RuntimeError("invalid_model_policy")
        attempts: list[dict[str, object]] = []
        last_error: str | None = None
        for model_index, model in enumerate(models):
            for retry_index in range(self._settings.openrouter_max_retries + 1):
                try:
                    payload = self._send_request(
                        model=model,
                        policy=policy,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        max_output_tokens=max_output_tokens,
                    )
                    payload["fallback_used"] = model_index > 0
                    payload["model"] = model
                    payload["agent_name"] = agent_name
                    payload["attempts"] = attempts + [{"model": model, "retry_index": retry_index, "status": "ok"}]
                    payload["retry_count"] = retry_index
                    payload["provider_sort"] = policy.provider_sort
                    payload["timeout_seconds"] = self._settings.openrouter_timeout_seconds
                    payload["max_output_tokens"] = max_output_tokens
                    parsed = _parse_json_output(str(payload.get("content") or "{}"))
                    return parsed, payload
                except Exception as exc:
                    last_error = type(exc).__name__
                    attempts.append({"model": model, "retry_index": retry_index, "status": "error", "error": last_error})
                    if retry_index < self._settings.openrouter_max_retries:
                        time.sleep(self._settings.openrouter_retry_backoff_seconds * (retry_index + 1))
        raise RuntimeError(last_error or "openrouter_failed")

    async def chat_json_async(
        self,
        *,
        agent_name: str,
        system_prompt: str,
        user_prompt: str,
        policy: ModelPolicy,
        max_output_tokens: int,
    ) -> tuple[dict[str, object], dict[str, object]]:
        models = _candidate_models(policy)
        if not models:
            raise RuntimeError("invalid_model_policy")
        attempts: list[dict[str, object]] = []
        last_error: str | None = None
        for model_index, model in enumerate(models):
            for retry_index in range(self._settings.openrouter_max_retries + 1):
                try:
                    payload = await self._send_request_async(
                        model=model,
                        policy=policy,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        max_output_tokens=max_output_tokens,
                    )
                    payload["fallback_used"] = model_index > 0
                    payload["model"] = model
                    payload["agent_name"] = agent_name
                    payload["attempts"] = attempts + [{"model": model, "retry_index": retry_index, "status": "ok"}]
                    payload["retry_count"] = retry_index
                    payload["provider_sort"] = policy.provider_sort
                    payload["timeout_seconds"] = self._settings.openrouter_timeout_seconds
                    payload["max_output_tokens"] = max_output_tokens
                    parsed = _parse_json_output(str(payload.get("content") or "{}"))
                    return parsed, payload
                except Exception as exc:
                    last_error = type(exc).__name__
                    attempts.append({"model": model, "retry_index": retry_index, "status": "error", "error": last_error})
                    if retry_index < self._settings.openrouter_max_retries:
                        await asyncio.sleep(self._settings.openrouter_retry_backoff_seconds * (retry_index + 1))
        raise RuntimeError(last_error or "openrouter_failed")

    def _send_request(
        self,
        *,
        model: str,
        policy: ModelPolicy,
        system_prompt: str,
        user_prompt: str,
        max_output_tokens: int,
    ) -> dict[str, object]:
        response = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {self._settings.openrouter_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "max_tokens": max_output_tokens,
                "provider": {"sort": policy.provider_sort},
                "response_format": {"type": "json_object"},
            },
            timeout=self._settings.openrouter_timeout_seconds,
        )
        response.raise_for_status()
        body = response.json()
        choice = (body.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        return {
            "content": message.get("content") or "{}",
            "usage": body.get("usage") or {},
        }

    async def _send_request_async(
        self,
        *,
        model: str,
        policy: ModelPolicy,
        system_prompt: str,
        user_prompt: str,
        max_output_tokens: int,
    ) -> dict[str, object]:
        async with httpx.AsyncClient(timeout=self._settings.openrouter_timeout_seconds) as client:
            response = await client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._settings.openrouter_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "max_tokens": max_output_tokens,
                    "provider": {"sort": policy.provider_sort},
                    "response_format": {"type": "json_object"},
                },
            )
        response.raise_for_status()
        body = response.json()
        choice = (body.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        return {
            "content": message.get("content") or "{}",
            "usage": body.get("usage") or {},
        }


def _parse_json_output(text: str) -> dict[str, object]:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"raw_text": text}


def _candidate_models(policy: ModelPolicy) -> tuple[str, ...]:
    seen: set[str] = set()
    models: list[str] = []
    for model in (policy.model, *policy.fallback_models):
        normalized = model.strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        models.append(normalized)
    return tuple(models)


def candidate_models(policy: ModelPolicy) -> tuple[str, ...]:
    return _candidate_models(policy)
