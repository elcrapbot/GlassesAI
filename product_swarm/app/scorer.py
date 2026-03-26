from __future__ import annotations

from app.models import Candidate, CropEvidence
from app.utils.images import compare_images_by_url
from app.utils.text import extract_keywords, overlap_score, product_type_hint


def score_candidate(candidate: Candidate, evidence: CropEvidence, *, crop_path: str | None = None) -> Candidate:
    title = candidate.title or ""
    brand_match = 1.0 if candidate.brand and evidence.brand_guess and candidate.brand.lower() == evidence.brand_guess.lower() else 0.0
    model_overlap = _model_overlap(candidate.model or candidate.title, evidence.model_fragments)
    ocr_overlap = overlap_score(evidence.ocr_text, title)
    token_support = _token_support(title=title, evidence=evidence)
    url_quality = _url_quality(candidate.url)
    browser_support = 1.0 if candidate.engine != "ocr_engine" else 0.0
    image_similarity = 0.0
    if crop_path and candidate.image_url:
        image_similarity = compare_images_by_url(crop_path, candidate.image_url)
    candidate.signals["ocr_overlap"] = round(ocr_overlap, 3)
    candidate.signals["model_overlap"] = round(model_overlap, 3)
    candidate.signals["brand_match"] = round(brand_match, 3)
    candidate.signals["image_similarity"] = round(image_similarity, 3)
    candidate.signals["token_support"] = round(token_support, 3)
    candidate.signals["url_quality"] = round(url_quality, 3)
    candidate.signals["browser_support"] = round(browser_support, 3)
    ocr_only_penalty = 0.12 if candidate.engine == "ocr_engine" else 0.0
    candidate.normalized_score = round(
        min(
            candidate.raw_confidence
            + (ocr_overlap * 0.25)
            + (model_overlap * 0.25)
            + (brand_match * 0.15)
            + (token_support * 0.15)
            + (url_quality * 0.15)
            + (browser_support * 0.05)
            + (image_similarity * 0.2)
            + (candidate.signals.get("cross_engine_support", 0.0) * 0.15),
            1.5,
        ),
        3,
    )
    candidate.normalized_score = round(max(candidate.normalized_score - ocr_only_penalty, 0.0), 3)
    candidate.fusion_explanation = {
        "engine": candidate.engine,
        "raw_confidence": candidate.raw_confidence,
        "score_components": {
            "ocr_overlap": round(ocr_overlap * 0.25, 3),
            "model_overlap": round(model_overlap * 0.25, 3),
            "brand_match": round(brand_match * 0.15, 3),
            "token_support": round(token_support * 0.15, 3),
            "url_quality": round(url_quality * 0.15, 3),
            "browser_support": round(browser_support * 0.05, 3),
            "image_similarity": round(image_similarity * 0.2, 3),
            "ocr_only_penalty": round(-ocr_only_penalty, 3),
        },
    }
    return candidate


def _model_overlap(text: str, models: list[str]) -> float:
    lowered = text.lower()
    if not models:
        return 0.0
    hits = sum(1 for fragment in models if fragment.lower() in lowered)
    return hits / max(len(models), 1)


def _token_support(*, title: str, evidence: CropEvidence) -> float:
    evidence_keywords = set(extract_keywords(evidence.ocr_text or evidence.visual_caption or "", max_terms=6))
    title_keywords = set(extract_keywords(title, max_terms=6))
    if not evidence_keywords or not title_keywords:
        return 0.0
    overlap = len(evidence_keywords & title_keywords) / max(len(evidence_keywords), 1)
    if evidence.category_hint and evidence.category_hint.lower() in title.lower():
        overlap += 0.2
    product_hint = product_type_hint(evidence.ocr_text or evidence.visual_caption or "")
    if product_hint and product_hint.lower() in title.lower():
        overlap += 0.2
    return min(overlap, 1.0)


def _url_quality(url: str | None) -> float:
    if not url:
        return 0.0
    lowered = url.lower()
    if any(token in lowered for token in {"duckduckgo.com", "html.duckduckgo.com"}):
        return 0.0
    if any(token in lowered for token in {"/dp/", "/gp/", "/product", "/products", "/item", "/itm/", "/sku/"}):
        return 1.0
    return 0.4
