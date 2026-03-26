from __future__ import annotations

import json
from pathlib import Path

from app.fusion import fuse_candidates
from app.fusion_explanation import write_fusion_explanation
from app.models import Candidate, CropEvidence
from app.scorer import score_candidate


def test_ocr_only_candidate_is_downgraded() -> None:
    evidence = _evidence()
    candidate = score_candidate(
        Candidate(
            engine="ocr_engine",
            source="ocr_evidence",
            crop_id="crop_001",
            query="acne control body wash",
            title="Acne Control Body Wash",
            url=None,
            image_url=None,
            price=None,
            brand="Acne",
            model=None,
            raw_confidence=0.5,
            signals={"ocr_overlap": 0.0, "model_overlap": 0.0, "brand_match": 0.0, "image_similarity": 0.0, "cross_engine_support": 0.0},
        ),
        evidence,
    )
    fused = fuse_candidates([candidate])
    assert fused[0].confidence_tier == "ocr_only"
    assert fused[0].normalized_score < 1.0
    assert fused[0].fusion_explanation["support"]["browser_present"] is False


def test_weak_browser_support_upgrades_ocr_candidate() -> None:
    evidence = _evidence()
    ocr = score_candidate(
        Candidate(
            engine="ocr_engine",
            source="ocr_evidence",
            crop_id="crop_001",
            query="acne control body wash",
            title="Acne Control Body Wash",
            url=None,
            image_url=None,
            price=None,
            brand="Acne",
            model=None,
            raw_confidence=0.5,
            signals={"ocr_overlap": 0.0, "model_overlap": 0.0, "brand_match": 0.0, "image_similarity": 0.0, "cross_engine_support": 0.0},
        ),
        evidence,
    )
    browser = score_candidate(
        Candidate(
            engine="generic_web_engine",
            source="web",
            crop_id="crop_001",
            query="acne control body wash",
            title="Acne Control Body Wash Treatment",
            url="https://example.com/product/acne-control-body-wash",
            image_url=None,
            price=None,
            brand="Acne",
            model=None,
            raw_confidence=0.25,
            signals={"ocr_overlap": 0.0, "model_overlap": 0.0, "brand_match": 0.0, "image_similarity": 0.0, "cross_engine_support": 0.0},
        ),
        evidence,
    )
    fused = fuse_candidates([ocr, browser])
    assert fused[0].confidence_tier in {"ocr_plus_weak_browser", "browser_candidate_confirmed"}
    assert fused[0].fusion_explanation["support"]["browser_present"] is True
    assert fused[0].normalized_score > ocr.normalized_score


def test_multi_engine_agreement_tier_is_explicit() -> None:
    evidence = _evidence()
    candidates = [
        score_candidate(
            Candidate(
                engine=engine,
                source="web",
                crop_id="crop_001",
                query="acne control body wash",
                title="Acne Control Body Wash",
                url=f"https://{host}/product/acne-control-body-wash",
                image_url=None,
                price=None,
                brand="Acne",
                model=None,
                raw_confidence=0.3,
                signals={"ocr_overlap": 0.0, "model_overlap": 0.0, "brand_match": 0.0, "image_similarity": 0.0, "cross_engine_support": 0.0},
            ),
            evidence,
        )
        for engine, host in [("generic_web_engine", "example.com"), ("amazon_engine", "amazon.com")]
    ]
    fused = fuse_candidates(candidates)
    assert fused[0].confidence_tier == "multi_engine_agreement"


def test_fusion_explanation_artifact_written(tmp_path: Path) -> None:
    evidence = _evidence()
    candidate = score_candidate(
        Candidate(
            engine="ocr_engine",
            source="ocr_evidence",
            crop_id="crop_001",
            query="acne control body wash",
            title="Acne Control Body Wash",
            url=None,
            image_url=None,
            price=None,
            brand="Acne",
            model=None,
            raw_confidence=0.5,
            signals={"ocr_overlap": 0.0, "model_overlap": 0.0, "brand_match": 0.0, "image_similarity": 0.0, "cross_engine_support": 0.0},
        ),
        evidence,
    )
    path = write_fusion_explanation(tmp_path, [candidate])
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["top_candidates"][0]["confidence_tier"] == "ocr_only"


def _evidence() -> CropEvidence:
    return CropEvidence(
        crop_id="crop_001",
        ocr_text="acne control body wash",
        ocr_confidence=0.6,
        model_fragments=[],
        brand_guess="Acne",
        visual_caption="Acne body wash",
        colors=["blue"],
        category_hint="body wash",
        phash="abc",
        notes=[],
    )
