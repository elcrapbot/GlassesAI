from __future__ import annotations

import asyncio
import json
import os
import socket
from dataclasses import dataclass
from typing import Mapping
from urllib import error, request

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_TIMEOUT_SECONDS = 8.0


@dataclass(slots=True)
class JudgeCallResult:
    output: dict[str, object] | None
    reason: str
    provider: str | None
    called: bool
    error: str | None = None


async def judge_selection(
    *,
    identifiers: Mapping[str, object],
    router_result: Mapping[str, object],
) -> JudgeCallResult:
    if not _env_flag("ENABLE_LLM_JUDGE", False):
        return JudgeCallResult(
            output=None,
            reason="provider_disabled",
            provider=_judge_provider(),
            called=False,
        )

    provider = _judge_provider()
    if provider != "openrouter":
        return JudgeCallResult(
            output=None,
            reason="unsupported_provider",
            provider=provider,
            called=False,
        )

    model = str(os.getenv("LLM_JUDGE_MODEL") or "").strip()
    if not model:
        return JudgeCallResult(
            output=None,
            reason="missing_model",
            provider=provider,
            called=False,
        )

    api_key = str(os.getenv("OPENROUTER_API_KEY") or "").strip()
    if not api_key:
        return JudgeCallResult(
            output=None,
            reason="missing_api_key",
            provider=provider,
            called=False,
        )

    timeout_seconds = _judge_timeout_seconds()
    try:
        payload = await asyncio.to_thread(
            _call_openrouter,
            api_key,
            model,
            timeout_seconds,
            _build_prompt_payload(identifiers=identifiers, router_result=router_result),
        )
    except TimeoutError:
        return JudgeCallResult(
            output=None,
            reason="timeout",
            provider=provider,
            called=True,
            error="request timed out",
        )
    except Exception as exc:
        return JudgeCallResult(
            output=None,
            reason="request_error",
            provider=provider,
            called=True,
            error=str(exc),
        )

    judge_output = _extract_judge_output(payload)
    if not isinstance(judge_output, dict):
        return JudgeCallResult(
            output=None,
            reason="invalid_output",
            provider=provider,
            called=True,
            error="response did not contain a JSON object",
        )

    return JudgeCallResult(
        output=judge_output,
        reason="judge_returned_output",
        provider=provider,
        called=True,
    )


def _call_openrouter(
    api_key: str,
    model: str,
    timeout_seconds: float,
    prompt_payload: dict[str, object],
) -> dict[str, object]:
    request_body = {
        "model": model,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a product-match judge. "
                    "Return only a JSON object matching the required schema."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(prompt_payload, ensure_ascii=True),
            },
        ],
    }
    payload = json.dumps(request_body).encode("utf-8")
    req = request.Request(
        OPENROUTER_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=timeout_seconds) as response:
            return json.loads(response.read().decode("utf-8"))
    except socket.timeout as exc:
        raise TimeoutError("request timed out") from exc
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"http_{exc.code}: {body[:400]}") from exc
    except error.URLError as exc:
        if isinstance(exc.reason, socket.timeout):
            raise TimeoutError("request timed out") from exc
        raise RuntimeError(f"url_error: {exc.reason}") from exc


def _build_prompt_payload(
    *,
    identifiers: Mapping[str, object],
    router_result: Mapping[str, object],
) -> dict[str, object]:
    candidates = router_result.get("candidates")
    top_candidates = candidates if isinstance(candidates, list) else []
    return {
        "task": (
            "Choose whether the router should keep its top candidate or stay unresolved. "
            "If unresolved, selected_candidate_index must be null and confidence_band must be unresolved. "
            "If selecting, choose only from the provided candidate indexes."
        ),
        "required_output_schema": {
            "decision": "select_candidate | unresolved",
            "selected_candidate_index": "integer index or null",
            "confidence_band": "high | medium | low | unresolved",
            "reasoning": ["short string reasons"],
            "corrected_fields": {
                "brand": "string or null",
                "model": "string or null",
                "product_type": "string or null",
            },
        },
        "identifiers": {
            "upc": identifiers.get("upc"),
            "brand": identifiers.get("brand"),
            "model": identifiers.get("model"),
            "ocr_text": identifiers.get("ocr_text"),
            "ocr_text_raw": identifiers.get("ocr_text_raw"),
        },
        "router_context": {
            "selection_decision": router_result.get("selection_decision"),
            "confidence_band": router_result.get("confidence_band"),
            "confidence_band_reasoning": router_result.get("confidence_band_reasoning"),
            "conflict_flags": router_result.get("conflict_flags"),
            "strategy_order": router_result.get("strategy_order"),
            "retailer_inference": router_result.get("retailer_inference"),
            "extracted_evidence": router_result.get("extracted_evidence"),
            "candidates": [
                {
                    "index": index,
                    "title": candidate.get("title"),
                    "brand": candidate.get("brand"),
                    "model": candidate.get("model"),
                    "source": candidate.get("source"),
                    "confidence": candidate.get("confidence"),
                    "match_type": candidate.get("match_type"),
                    "representative_price": candidate.get("representative_price"),
                    "score_reasons": candidate.get("score_reasons"),
                    "why_this_won": candidate.get("why_this_won"),
                }
                for index, candidate in enumerate(top_candidates[:3])
                if isinstance(candidate, Mapping)
            ],
        },
    }


def _extract_judge_output(payload: object) -> dict[str, object] | None:
    if not isinstance(payload, dict):
        return None
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return None
    first_choice = choices[0]
    if not isinstance(first_choice, dict):
        return None
    message = first_choice.get("message")
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    text = _content_to_text(content)
    if not text:
        return None
    return _parse_json_object(text)


def _content_to_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for item in content:
        if not isinstance(item, dict):
            continue
        text = item.get("text")
        if isinstance(text, str):
            parts.append(text)
    return "\n".join(parts)


def _parse_json_object(text: str) -> dict[str, object] | None:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3:
            stripped = "\n".join(lines[1:-1]).strip()
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            parsed = json.loads(stripped[start : end + 1])
        except json.JSONDecodeError:
            return None
    return parsed if isinstance(parsed, dict) else None


def _judge_provider() -> str:
    return str(os.getenv("LLM_JUDGE_PROVIDER") or "").strip().lower()


def _judge_timeout_seconds() -> float:
    raw = os.getenv("LLM_JUDGE_TIMEOUT_SECONDS")
    try:
        return max(float(raw or DEFAULT_TIMEOUT_SECONDS), 0.1)
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT_SECONDS


def _env_flag(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}
