from __future__ import annotations

import base64
import json
import mimetypes
import urllib.request
from pathlib import Path
from typing import Mapping

from .config import BridgeConfig
from .types import LLMQuery, LLMResult


class ProviderError(RuntimeError):
    pass


def load_image_data_url(image_path: str) -> str:
    path = Path(image_path).expanduser().resolve()
    mime_type, _ = mimetypes.guess_type(path.name)
    mime_type = mime_type or "application/octet-stream"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


class BaseProvider:
    provider_name: str

    def __init__(self, config: BridgeConfig) -> None:
        self.config = config

    def query(self, request: LLMQuery) -> LLMResult:
        raise NotImplementedError

    def _post_json(
        self,
        url: str,
        headers: dict[str, str],
        payload: Mapping[str, object],
    ) -> dict[str, object]:
        req = urllib.request.Request(
            url=url,
            data=json.dumps(dict(payload)).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                **headers,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as exc:  # pragma: no cover - network errors vary
            raise ProviderError(str(exc)) from exc

    @staticmethod
    def _extract_text(data: dict[str, object]) -> str:
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ProviderError("No choices in provider response")
        first = choices[0]
        if not isinstance(first, dict):
            raise ProviderError("Malformed provider response")
        message = first.get("message")
        if not isinstance(message, dict):
            raise ProviderError("Missing message in provider response")
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            texts: list[str] = []
            for item in content:
                if isinstance(item, dict) and isinstance(item.get("text"), str):
                    texts.append(item["text"])
            if texts:
                return "\n".join(texts)
        raise ProviderError("Could not extract text from provider response")

    @staticmethod
    def _build_messages(request: LLMQuery) -> list[dict[str, object]]:
        messages: list[dict[str, object]] = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        user_parts: list[dict[str, object]] = [{"type": "text", "text": request.prompt}]
        image_ref = request.image_data_url or request.image_url
        if image_ref:
            user_parts.append({"type": "image_url", "image_url": {"url": image_ref}})
        messages.append({"role": "user", "content": user_parts})
        return messages


class OpenAIProvider(BaseProvider):
    provider_name = "openai"

    def query(self, request: LLMQuery) -> LLMResult:
        if not self.config.openai_api_key:
            raise ProviderError("OPENAI_API_KEY is not set")
        payload = {
            "model": self.config.openai_model,
            "messages": self._build_messages(request),
        }
        data = self._post_json(
            url="https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.config.openai_api_key}"},
            payload=payload,
        )
        return LLMResult(
            provider=self.provider_name,
            model=self.config.openai_model,
            text=self._extract_text(data),
            raw=data,
        )


class OpenRouterProvider(BaseProvider):
    provider_name = "openrouter"

    def query(self, request: LLMQuery) -> LLMResult:
        if not self.config.openrouter_api_key:
            raise ProviderError("OPENROUTER_API_KEY is not set")
        headers = {"Authorization": f"Bearer {self.config.openrouter_api_key}"}
        if self.config.openrouter_app_url:
            headers["HTTP-Referer"] = self.config.openrouter_app_url
        if self.config.openrouter_app_name:
            headers["X-Title"] = self.config.openrouter_app_name
        payload = {
            "model": self.config.openrouter_model,
            "messages": self._build_messages(request),
        }
        data = self._post_json(
            url="https://openrouter.ai/api/v1/chat/completions",
            headers=headers,
            payload=payload,
        )
        return LLMResult(
            provider=self.provider_name,
            model=self.config.openrouter_model,
            text=self._extract_text(data),
            raw=data,
        )


def make_provider(config: BridgeConfig) -> BaseProvider:
    if config.provider == "openai":
        return OpenAIProvider(config)
    if config.provider == "openrouter":
        return OpenRouterProvider(config)
    raise ProviderError(f"Unsupported provider: {config.provider}")
