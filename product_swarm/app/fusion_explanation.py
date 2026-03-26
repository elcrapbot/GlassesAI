from __future__ import annotations

from pathlib import Path

from app.fusion import build_fusion_explanation
from app.models import Candidate
from app.utils.files import write_json


def write_fusion_explanation(job_dir: Path, candidates: list[Candidate]) -> Path:
    path = job_dir / "fusion_explanation.json"
    write_json(path, build_fusion_explanation(candidates))
    return path
