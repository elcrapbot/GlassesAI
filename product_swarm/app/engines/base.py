from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from app.config import Settings
from app.models import Candidate, CropEvidence, CropRecord, SearchQuery
from app.persistence import Persistence


class BaseEngine(ABC):
    name: str

    @abstractmethod
    async def search_crop(
        self,
        crop: CropRecord,
        evidence: CropEvidence,
        queries: list[SearchQuery],
        settings: Settings,
        persistence: Persistence,
        browser: Any | None,
    ) -> list[Candidate]:
        raise NotImplementedError
