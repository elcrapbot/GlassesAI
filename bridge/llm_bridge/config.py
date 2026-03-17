from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class BridgeConfig:
    provider: str
    timeout: int
    openai_api_key: str
    openai_model: str
    openrouter_api_key: str
    openrouter_model: str
    openrouter_app_url: str
    openrouter_app_name: str


def load_config() -> BridgeConfig:
    return BridgeConfig(
        provider=os.getenv("LLM_PROVIDER", "openrouter").strip().lower(),
        timeout=int(os.getenv("LLM_REQUEST_TIMEOUT", "120")),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini").strip(),
        openrouter_api_key=os.getenv("OPENROUTER_API_KEY", "").strip(),
        openrouter_model=os.getenv("OPENROUTER_MODEL", "openai/gpt-4.1-mini").strip(),
        openrouter_app_url=os.getenv("OPENROUTER_APP_URL", "").strip(),
        openrouter_app_name=os.getenv("OPENROUTER_APP_NAME", "GlassesAI").strip(),
    )
