from __future__ import annotations

from typing import Any

from app.config import Settings
from app.engines.base import BaseEngine
from app.engines.parser_utils import normalize_candidate
from app.models import Candidate, CropEvidence, CropRecord, SearchQuery
from app.persistence import Persistence


class OCREngine(BaseEngine):
    name = "ocr_engine"

    async def search_crop(
        self,
        crop: CropRecord,
        evidence: CropEvidence,
        queries: list[SearchQuery],
        settings: Settings,
        persistence: Persistence,
        browser: Any | None,
    ) -> list[Candidate]:
        del crop, queries, settings, persistence, browser
        if not evidence.ocr_text:
            return []
        return [
            normalize_candidate(
                engine=self.name,
                source="ocr_evidence",
                crop_id=evidence.crop_id,
                query=evidence.ocr_text,
                title=evidence.ocr_text,
                url=None,
                image_url=None,
                price=None,
                brand=evidence.brand_guess,
                model=evidence.model_fragments[0] if evidence.model_fragments else None,
                raw_confidence=max(evidence.ocr_confidence, 0.2),
                raw={"notes": evidence.notes},
            )
        ]
