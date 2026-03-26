from __future__ import annotations

from app.config import Settings
from app.models import CropEvidence, SearchQuery
from app.utils.text import (
    evidence_quality_score,
    extract_keywords,
    fuzzy_shorten,
    product_type_hint,
)


def build_queries(evidence: CropEvidence, settings: Settings) -> list[SearchQuery]:
    queries: list[tuple[str, str]] = []
    quality = evidence_quality_score(
        ocr_text=evidence.ocr_text,
        ocr_confidence=evidence.ocr_confidence,
        brand_guess=evidence.brand_guess,
        model_fragments=evidence.model_fragments,
    )
    keywords = extract_keywords(evidence.ocr_text)
    product_hint = product_type_hint(evidence.ocr_text or evidence.visual_caption or "")
    if evidence.ocr_text:
        queries.append(("ocr_exact", evidence.ocr_text))
        queries.append(("ocr_fuzzy", fuzzy_shorten(evidence.ocr_text, 6)))
    if keywords:
        queries.append(("ocr_keywords", " ".join(keywords[:4])))
    if product_hint:
        queries.append(("product_type", product_hint))
    for fragment in evidence.model_fragments:
        queries.append(("model", fragment))
    if evidence.brand_guess and evidence.category_hint and quality >= 0.45:
        queries.append(("brand_category", f"{evidence.brand_guess} {evidence.category_hint}"))
    if evidence.brand_guess and product_hint and quality >= 0.45:
        queries.append(("brand_product_type", f"{evidence.brand_guess} {product_hint}"))
    if evidence.visual_caption:
        queries.append(("caption", evidence.visual_caption))
    if evidence.brand_guess and quality >= 0.45:
        queries.append(("retailer_restricted", f"site:amazon.{settings.amazon_region} {evidence.brand_guess}"))
        queries.append(("china_source", f"site:taobao.com {evidence.brand_guess}"))
        queries.append(("china_source", f"site:jd.com {evidence.brand_guess}"))
    if evidence.ocr_text:
        queries.append(("fallback_general", f"{evidence.ocr_text} product"))
    if evidence.visual_caption and not evidence.ocr_text:
        queries.append(("fallback_general", f"{evidence.visual_caption} product"))
    result: list[SearchQuery] = []
    seen: set[str] = set()
    for priority, (query_type, query) in enumerate(queries, start=1):
        normalized = " ".join(query.split()).strip()
        if not normalized:
            continue
        key = normalized.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(SearchQuery(crop_id=evidence.crop_id, query=normalized, query_type=query_type, priority=priority))
        if len(result) >= settings.max_queries_per_crop:
            break
    return result
