from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class LLMQuery:
    prompt: str
    image_url: str | None = None
    image_data_url: str | None = None
    system_prompt: str | None = None


@dataclass(frozen=True)
class LLMResult:
    provider: str
    model: str
    text: str
    raw: dict[str, Any]
