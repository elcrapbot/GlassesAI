from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from runtime import faiss_available, open_clip_available

REFERENCE_CATALOG_PATH = Path(__file__).resolve().parent / "data" / "reference_catalog.json"
REFERENCE_IMAGE_DIR = Path(__file__).resolve().parent / "data" / "reference_images"


@dataclass(slots=True)
class VisualCandidate:
    product_id: str | None
    product_name: str
    similarity: float
    source: str
    image_path: str | None = None
    metadata: dict[str, object] | None = None


@dataclass(slots=True)
class VisualRetrievalResult:
    candidates: list[VisualCandidate]
    signal_strength: float
    best_candidate: VisualCandidate | None
    blocker: str | None
    mode: str

    def as_dict(self) -> dict[str, object]:
        return {
            "visual_candidates": [asdict(candidate) for candidate in self.candidates],
            "visual_signal_strength": self.signal_strength,
            "best_visual_candidate": asdict(self.best_candidate) if self.best_candidate else None,
            "visual_blocker": self.blocker,
            "retrieval_mode": self.mode,
        }


def load_reference_catalog() -> list[dict[str, object]]:
    if not REFERENCE_CATALOG_PATH.is_file():
        return []
    try:
        raw = json.loads(REFERENCE_CATALOG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def retrieve_visual_candidates(
    image: Any,
    *,
    crop_type: str,
    quality_score: float,
    top_k: int = 5,
) -> VisualRetrievalResult:
    del image
    catalog = load_reference_catalog()
    if quality_score < 0.35:
        return VisualRetrievalResult([], 0.0, None, "low_crop_quality", "disabled")
    if crop_type == "generic_brown_box":
        return VisualRetrievalResult([], 0.0, None, "retrieval_disabled_by_route", "disabled")
    if not catalog or not REFERENCE_IMAGE_DIR.is_dir():
        return VisualRetrievalResult([], 0.0, None, "reference_corpus_missing", "blocked")
    if not open_clip_available:
        return VisualRetrievalResult([], 0.0, None, "visual_backend_unavailable", "blocked")
    if not faiss_available:
        return VisualRetrievalResult([], 0.0, None, "visual_index_unavailable", "blocked")

    # Index construction is intentionally deferred until a repo-controlled image corpus exists.
    candidates = [
        VisualCandidate(
            product_id=str(item.get("product_id")) if item.get("product_id") is not None else None,
            product_name=str(item.get("product_name") or "Unknown reference item"),
            similarity=0.0,
            source="reference_catalog",
            image_path=str(item.get("image_path")) if item.get("image_path") else None,
            metadata={"status": "index_not_built"},
        )
        for item in catalog[: max(top_k, 1)]
    ]
    best = candidates[0] if candidates else None
    return VisualRetrievalResult(candidates, 0.0, best, "reference_index_not_built", "blocked")
