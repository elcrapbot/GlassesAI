from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent / "data"
LOCAL_CATALOG_PATH = DATA_DIR / "local_catalog.json"
_local_catalog: list[dict[str, Any]] = []


async def init_cache() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    _load_local_catalog()


def get_local_catalog() -> list[dict[str, Any]]:
    if not _local_catalog and LOCAL_CATALOG_PATH.is_file():
        _load_local_catalog()
    return list(_local_catalog)


def _load_local_catalog() -> None:
    global _local_catalog
    if not LOCAL_CATALOG_PATH.is_file():
        _local_catalog = []
        return
    raw = json.loads(LOCAL_CATALOG_PATH.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        _local_catalog = [item for item in raw if isinstance(item, dict)]
        return
    _local_catalog = []
