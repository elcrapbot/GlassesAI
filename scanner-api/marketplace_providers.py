from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from marketplace_types import NormalizedProduct


class ProviderError(Exception):
    pass


class ProviderTimeoutError(ProviderError):
    pass


class ProviderMalformedResponseError(ProviderError):
    pass


class ProviderConfigError(ProviderError):
    pass


class MarketplaceProvider(ABC):
    provider_name: str

    @abstractmethod
    def is_configured(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def search_product(
        self,
        query: str,
        *,
        brand: str | None = None,
        upc: str | None = None,
        model: str | None = None,
    ) -> list[NormalizedProduct]:
        raise NotImplementedError

    @abstractmethod
    def get_product_details(self, product_id: str) -> NormalizedProduct | None:
        raise NotImplementedError


def clean_text(value: object) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).strip().split())
    return text or None


def to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def to_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def confidence_from_match(
    *,
    query: str,
    title: str | None,
    brand: str | None = None,
    model: str | None = None,
    upc: str | None = None,
) -> float:
    title_text = clean_text(title) or ""
    query_tokens = set(_tokenize(query))
    title_tokens = set(_tokenize(title_text))
    if not query_tokens or not title_tokens:
        return 0.0

    overlap = len(query_tokens.intersection(title_tokens))
    union = len(query_tokens.union(title_tokens))
    score = 0.2 + (0.55 * (overlap / max(union, 1)))

    normalized_title = title_text.lower()
    if brand and brand.lower() in normalized_title:
        score += 0.08
    if model and model.lower() in normalized_title:
        score += 0.1
    if upc and upc in "".join(ch for ch in normalized_title if ch.isdigit()):
        score += 0.12
    return max(0.0, min(round(score, 3), 1.0))


def _tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in text.lower().split():
        cleaned = "".join(ch for ch in raw if ch.isalnum())
        if cleaned:
            tokens.append(cleaned)
    return tokens
