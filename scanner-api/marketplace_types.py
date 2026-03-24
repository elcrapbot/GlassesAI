from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from lookup_engine import PriceResult, build_price_result


@dataclass(slots=True)
class NormalizedProduct:
    provider: str
    provider_product_id: str
    title: str
    brand: str | None = None
    price: float | None = None
    currency: str | None = None
    image_url: str | None = None
    product_url: str | None = None
    rating: float | None = None
    review_count: int | None = None
    availability: str | None = None
    upc: str | None = None
    model: str | None = None
    confidence: float = 0.0
    raw_response: dict[str, Any] | list[Any] | None = None

    def as_dict(self) -> dict[str, object]:
        return asdict(self)

    def to_price_result(self, *, query: str | None = None) -> PriceResult:
        return build_price_result(
            source_type="marketplace_enrichment",
            source=self.provider,
            product_name=self.title,
            price=self.price,
            page_url=self.product_url,
            image_url=self.image_url,
            query=query,
            match_type="marketplace_api",
            confidence=self.confidence,
        )
