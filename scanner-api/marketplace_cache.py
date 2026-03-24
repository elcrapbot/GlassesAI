from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent / "data" / "marketplace_cache"


def load_cache(
    provider: str, lookup_type: str, *, upc: str | None, query: str | None, model: str | None
) -> dict[str, Any] | None:
    path = _cache_path(provider, lookup_type, upc=upc, query=query, model=model)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def store_cache(
    provider: str,
    lookup_type: str,
    *,
    upc: str | None,
    query: str | None,
    model: str | None,
    payload: dict[str, Any],
) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    body = dict(payload)
    body["provider"] = provider
    body["lookup_type"] = lookup_type
    body["timestamp"] = datetime.now(UTC).isoformat()
    _cache_path(provider, lookup_type, upc=upc, query=query, model=model).write_text(
        json.dumps(body, indent=2),
        encoding="utf-8",
    )


def cache_key(*, upc: str | None, query: str | None, model: str | None) -> str:
    if upc:
        return f"upc_{_normalize(upc)}"
    if query:
        return f"query_{_digest(_normalize(query))}"
    if model:
        return f"model_{_digest(_normalize(model))}"
    return "empty"


def _cache_path(
    provider: str, lookup_type: str, *, upc: str | None, query: str | None, model: str | None
) -> Path:
    key = cache_key(upc=upc, query=query, model=model)
    return DATA_DIR / f"{provider}_{lookup_type}_{key}.json"


def _normalize(value: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else " " for ch in value).strip()


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()
