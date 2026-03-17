from __future__ import annotations

from .config import load_config
from .providers import load_image_data_url, make_provider
from .types import LLMQuery, LLMResult


def run_query(
    prompt: str,
    *,
    image_path: str | None = None,
    image_url: str | None = None,
    image_data_url: str | None = None,
    system_prompt: str | None = None,
) -> LLMResult:
    config = load_config()
    provider = make_provider(config)
    if image_path:
        image_data_url = load_image_data_url(image_path)
    query = LLMQuery(
        prompt=prompt,
        image_url=image_url,
        image_data_url=image_data_url,
        system_prompt=system_prompt,
    )
    return provider.query(query)
