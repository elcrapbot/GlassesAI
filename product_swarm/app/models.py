from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import TypeAlias

JSONDict: TypeAlias = dict[str, object]


@dataclass(slots=True)
class CropRecord:
    crop_id: str
    image_path: str
    box: tuple[int, int, int, int]
    width: int
    height: int
    quality_score: float
    phash: str
    source: str

    def as_dict(self) -> JSONDict:
        return asdict(self)

    def storage_dict(self) -> JSONDict:
        return {
            "crop_id": self.crop_id,
            "image_path": self.image_path,
            "width": self.width,
            "height": self.height,
            "phash": self.phash,
            "source": self.source,
            "payload": self.as_dict(),
        }


@dataclass(slots=True)
class CropEvidence:
    crop_id: str
    ocr_text: str
    ocr_confidence: float
    model_fragments: list[str]
    brand_guess: str | None
    visual_caption: str | None
    colors: list[str]
    category_hint: str | None
    phash: str
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> JSONDict:
        return asdict(self)


@dataclass(slots=True)
class SearchQuery:
    crop_id: str
    query: str
    query_type: str
    priority: int

    def as_dict(self) -> JSONDict:
        return asdict(self)


@dataclass(slots=True)
class Candidate:
    engine: str
    source: str
    crop_id: str
    query: str
    title: str
    url: str | None
    image_url: str | None
    price: str | None
    brand: str | None
    model: str | None
    raw_confidence: float
    signals: dict[str, float]
    normalized_score: float = 0.0
    confidence_tier: str = "unclassified"
    fusion_explanation: dict[str, object] = field(default_factory=dict)
    raw: dict[str, object] = field(default_factory=dict)

    def as_dict(self) -> JSONDict:
        return asdict(self)

    def storage_dict(self) -> JSONDict:
        return {
            "engine": self.engine,
            "source": self.source,
            "crop_id": self.crop_id,
            "query": self.query,
            "title": self.title,
            "url": self.url,
            "image_url": self.image_url,
            "price": self.price,
            "brand": self.brand,
            "model": self.model,
            "raw_confidence": self.raw_confidence,
            "normalized_score": self.normalized_score,
            "confidence_tier": self.confidence_tier,
            "payload": self.as_dict(),
        }


@dataclass(slots=True)
class EngineRun:
    job_id: str
    crop_id: str
    engine: str
    status: str
    query_count: int
    message: str | None = None

    def as_dict(self) -> JSONDict:
        return asdict(self)


@dataclass(slots=True)
class CropResult:
    crop: JSONDict
    evidence: JSONDict
    queries: list[JSONDict]
    candidates: list[JSONDict]
    best_candidate: JSONDict | None

    def as_dict(self) -> JSONDict:
        return asdict(self)


CropPayload: TypeAlias = tuple[CropRecord, CropEvidence, list[SearchQuery]]
CropEngineOutput: TypeAlias = tuple[CropRecord, CropEvidence, list[SearchQuery], list[Candidate]]
