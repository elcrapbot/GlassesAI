from __future__ import annotations

import hashlib
import json
from pathlib import Path


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def deterministic_job_id(image_path: Path) -> str:
    digest = hashlib.sha1(str(image_path.resolve()).encode("utf-8")).hexdigest()[:10]
    return f"{image_path.stem}-{digest}"


def allocate_job_id(image_path: Path, output_dir: Path) -> str:
    base = deterministic_job_id(image_path)
    if not (output_dir / base).exists():
        return base
    suffix = 2
    while True:
        candidate = f"{base}-run{suffix:02d}"
        if not (output_dir / candidate).exists():
            return candidate
        suffix += 1
