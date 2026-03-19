from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tempfile
from typing import Any

from barcode import extract_barcode_candidate_regions, extract_barcode_details
from confidence import choose_best_candidate
from decision import make_decision
from detector import CropProposal, propose_crops
from evidence import build_decision_evidence
from glare import deskew, reduce_glare
from lookup_engine import PriceResult, parallel_lookup
from ocr_extractor import extract_identifiers
from quality import assess_crop_quality
from retailer_search import search_crop_matches
from routing import classify_crop_type
from runtime import cv2, decode_image_bytes, dependency_report, numpy_available, opencv_available
from visual_fusion import compute_visual_support, tokenize
from visual_lookup import run_visual_lookup
from visual_retrieval import load_reference_catalog, retrieve_visual_candidates

MAX_SCAN_DIMENSION = 1600
FURTHER_ANALYSIS_CONFIDENCE = 0.6


@dataclass(slots=True)
class ScanOptions:
    day: str = "default"
    dump_dir: Path | None = None
    source_name: str | None = None
    max_item_searches: int | None = None


async def scan_image_bytes(raw: bytes, options: ScanOptions | None = None) -> dict[str, object]:
    options = options or ScanOptions()
    if not numpy_available or not opencv_available:
        return _error_result(
            "missing_runtime_dependencies",
            dependencies=dependency_report(),
            source_name=options.source_name,
        )

    image = decode_image_bytes(raw)
    if image is None:
        return _error_result("decode_failed", source_name=options.source_name)

    barcode_ready = _prepare_barcode_image(image)
    processed = _prepare_image(image)
    proposals = _merge_proposals_with_barcode_regions(processed, barcode_ready)
    if not proposals:
        return _empty_scan_result(processed, options)

    crop_results: list[dict[str, object]] = []
    top_level_decisions: list[dict[str, object]] = []
    further_analysis: list[dict[str, object]] = []
    search_limit = options.max_item_searches if options.max_item_searches is not None else len(proposals)
    search_limit = max(0, min(search_limit, len(proposals)))
    reference_corpus = load_reference_catalog()
    retrieval_modes: set[str] = set()
    for index, proposal in enumerate(proposals):
        crop = proposal.crop
        quality = assess_crop_quality(crop, crop_box=proposal.box)
        padded_crop = _extract_box(processed, proposal.box, extra_padding_ratio=0.1)
        whole_image_barcode = processed if index < 2 else None
        barcode = _resolve_barcode(crop, padded_crop=padded_crop, whole_image=whole_image_barcode)
        identifiers = extract_identifiers(crop)
        identifiers["upc"] = barcode["value"]
        identifiers["barcode_source"] = barcode["source"]
        identifiers["quality_blockers"] = list(quality.blockers)
        identifiers["crop_quality_score"] = quality.quality_score
        identifiers["blur_score"] = quality.blur_score
        identifiers["glare_score"] = quality.glare_score

        route = classify_crop_type(crop, quality=quality, ocr_hint=str(identifiers.get("ocr_text_raw") or ""))
        visual_result = retrieve_visual_candidates(
            crop,
            crop_type=route.crop_type,
            quality_score=quality.quality_score,
        ).as_dict()
        retrieval_modes.add(str(visual_result.get("retrieval_mode") or "blocked"))
        identifiers["visual_signal_strength"] = visual_result["visual_signal_strength"]

        lookup_candidates = await parallel_lookup(identifiers)
        retailer_candidates: list[PriceResult] = []
        if index < search_limit and route.crop_type != "generic_brown_box":
            retailer_candidates = await search_crop_matches(
                identifiers,
                crop_index=index,
                crop_count=len(proposals),
            )
        all_candidates = [*lookup_candidates, *retailer_candidates]
        best_candidate, scored_candidates = choose_best_candidate(identifiers, all_candidates)
        ocr_tokens = tokenize(identifiers.get("ocr_text_raw") or identifiers.get("ocr_text"))
        barcode_count = 1 if identifiers.get("upc") else 0
        status_before_visual = _classify_signal_status(
            identifiers=identifiers,
            best_candidate=best_candidate,
            candidates=all_candidates,
        )
        retry_triggered = status_before_visual in {"WEAK_SIGNAL", "NO_SIGNAL"}
        visual_lookup_result: dict[str, object] | None = None
        visual_support = {
            "support_score": 0.0,
            "agreement_tokens": [],
            "visual_status": "NONE",
            "top_match": None,
            "match_count": 0,
        }
        visual_lookup_reason = "not_needed"
        if retry_triggered:
            visual_lookup_result = _run_visual_candidate_lookup(crop)
            visual_support = compute_visual_support(visual_lookup_result, ocr_tokens, barcode_count)
            visual_lookup_reason = str(visual_lookup_result.get("reason") or "unknown")
        identifiers["visual_support_score"] = visual_support["support_score"]
        identifiers["visual_support_status"] = visual_support["visual_status"]
        identifiers["visual_agreement_count"] = len(visual_support["agreement_tokens"])

        retrieval_failure_reason = _choose_retrieval_failure_reason(
            all_candidates,
            identifiers=identifiers,
            visual_result=visual_result,
            route_name=route.crop_type,
            quality_blockers=quality.blockers,
        )
        decision_evidence = build_decision_evidence(
            identifiers,
            best_candidate,
            visual_result,
            visual_lookup_result,
            visual_support,
            retrieval_failure_reason,
            quality.blockers,
        )
        identifiers["decision_evidence"] = decision_evidence
        decision = await make_decision(best_candidate, all_candidates, identifiers, options.day)
        status, validation, review_decision, reason = _finalize_result_state(
            initial_status=status_before_visual,
            decision=decision,
            visual_support=visual_support,
            barcode_count=barcode_count,
            ocr_tokens=ocr_tokens,
            retrieval_failure_reason=retrieval_failure_reason,
            visual_lookup_reason=visual_lookup_reason,
        )
        analysis_candidates = _collect_further_analysis_candidates(
            crop_index=index,
            scored_candidates=scored_candidates,
        )
        crop_path = _dump_crop(options.dump_dir, options.source_name, index, crop)

        crop_result = {
            "crop_index": index,
            "crop_box": {
                "x": proposal.box[0],
                "y": proposal.box[1],
                "w": proposal.box[2],
                "h": proposal.box[3],
            },
            "crop_source": proposal.source,
            "upc": identifiers.get("upc"),
            "barcode_source": identifiers.get("barcode_source"),
            "ocr_confidence": identifiers.get("ocr_confidence"),
            "ocr_text": identifiers.get("ocr_text"),
            "ocr_text_raw": identifiers.get("ocr_text_raw"),
            "ocr_tokens": ocr_tokens,
            "ocr_token_count": len(ocr_tokens),
            "ocr_engine": identifiers.get("ocr_engine"),
            "crop_type": route.crop_type,
            "crop_quality_score": quality.quality_score,
            "blur_score": quality.blur_score,
            "glare_score": quality.glare_score,
            "quality_blockers": quality.blockers,
            "status": status,
            "confidence": max(
                float(best_candidate.get("confidence") or 0.0),
                float(visual_support.get("support_score") or 0.0),
            ),
            "barcode_count": barcode_count,
            "decision_result": review_decision,
            "validation": validation,
            "depth": 0,
            "retry_triggered": retry_triggered,
            "reason": reason,
            "crop_path": str(crop_path) if crop_path else None,
            "analysis_threshold": FURTHER_ANALYSIS_CONFIDENCE,
            "analysis_candidates": analysis_candidates,
            "candidate_matches": [_serialize_candidate(candidate) for candidate in all_candidates],
            "best_candidate": best_candidate,
            "retrieval_failure_reason": retrieval_failure_reason,
            "decision_evidence": decision_evidence,
            "route_reason": route.route_reason,
            "visual_lookup": visual_lookup_result,
            "visual_support": visual_support,
            **visual_result,
            "decision": decision,
        }
        crop_results.append(crop_result)
        top_level_decisions.append(decision)
        further_analysis.extend(analysis_candidates)

    hits = [item for item in top_level_decisions if item["action"] in {"hit", "possible"}]
    if len(hits) == 1:
        summary = hits[0]["speech"]
    elif hits:
        summary = f"{len(hits)} candidates."
    else:
        summary = "Skip."

    retrieval_mode = "blocked"
    if "live" in retrieval_modes:
        retrieval_mode = "live"
    elif "disabled" in retrieval_modes and len(retrieval_modes) == 1:
        retrieval_mode = "disabled"
    semantic_stage_reached, semantic_passed = _summarize_semantic_status(crop_results, top_level_decisions)

    return {
        "decisions": hits or [{"action": "skip", "speech": "Skip.", "evidence": ["no evidence-backed hit or possible decision was produced"]}],
        "summary_speech": summary,
        "meta": {
            "error": None,
            "source_name": options.source_name,
            "width": int(processed.shape[1]),
            "height": int(processed.shape[0]),
            "crop_count": len(proposals),
            "searched_item_count": search_limit,
            "further_analysis_count": len(further_analysis),
            "day": options.day,
            "dependencies": dependency_report(),
            "semantic_stage_reached": semantic_stage_reached,
            "semantic_passed": semantic_passed,
            "retrieval_mode": retrieval_mode,
            "reference_corpus_size": len(reference_corpus),
        },
        "crops": crop_results,
        "further_analysis": further_analysis,
    }


async def scan_image_path(path: Path, options: ScanOptions | None = None) -> dict[str, object]:
    options = options or ScanOptions(source_name=path.name)
    return await scan_image_bytes(path.read_bytes(), options)


def _dump_crop(dump_dir: Path | None, source_name: str | None, index: int, crop: Any) -> Path | None:
    if dump_dir is None or cv2 is None:
        return None
    dump_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(source_name or "scan").stem
    crop_path = dump_dir / f"{stem}_crop_{index}.jpg"
    cv2.imwrite(str(crop_path), crop)
    return crop_path


def _prepare_image(image: Any) -> Any:
    prepared = _downscale_for_scan(image)
    return deskew(reduce_glare(prepared))


def _prepare_barcode_image(image: Any) -> Any:
    return deskew(reduce_glare(image))


def _downscale_for_scan(image: Any) -> Any:
    if cv2 is None or image is None or not getattr(image, "size", 0):
        return image
    height, width = image.shape[:2]
    longest_side = max(height, width)
    if longest_side <= MAX_SCAN_DIMENSION:
        return image
    scale = MAX_SCAN_DIMENSION / float(longest_side)
    new_size = (max(1, int(width * scale)), max(1, int(height * scale)))
    return cv2.resize(image, new_size, interpolation=cv2.INTER_AREA)


def _resolve_barcode(crop: Any, *, padded_crop: Any, whole_image: Any | None) -> dict[str, object]:
    for variant_name, image in (
        ("proposal", crop),
        ("padded", padded_crop),
        ("whole_image", whole_image),
    ):
        if image is None or not getattr(image, "size", 0):
            continue
        result = extract_barcode_details(image)
        if result.get("value"):
            source = str(result.get("source") or "unknown")
            return {"value": result["value"], "source": f"{variant_name}:{source}"}
    return {"value": None, "source": None}


def _extract_box(image: Any, box: tuple[int, int, int, int], *, extra_padding_ratio: float) -> Any:
    if image is None or not getattr(image, "size", 0):
        return image
    x, y, width, height = box
    pad_x = int(width * extra_padding_ratio)
    pad_y = int(height * extra_padding_ratio)
    x1 = max(0, x - pad_x)
    y1 = max(0, y - pad_y)
    x2 = min(image.shape[1], x + width + pad_x)
    y2 = min(image.shape[0], y + height + pad_y)
    return image[y1:y2, x1:x2]


def _merge_proposals_with_barcode_regions(processed: Any, barcode_ready: Any) -> list[CropProposal]:
    proposals = list(propose_crops(processed))
    barcode_regions = extract_barcode_candidate_regions(barcode_ready)
    seen = {proposal.box for proposal in proposals}
    for box, crop in barcode_regions:
        normalized_box = _normalize_box_for_processed(box, barcode_ready_shape=barcode_ready.shape[:2], processed_shape=processed.shape[:2])
        if normalized_box in seen:
            continue
        seen.add(normalized_box)
        proposals.insert(0, CropProposal(box=normalized_box, crop=crop, source="barcode_detector", priority=1.0))
    return proposals


def _normalize_box_for_processed(
    box: tuple[int, int, int, int],
    *,
    barcode_ready_shape: tuple[int, int],
    processed_shape: tuple[int, int],
) -> tuple[int, int, int, int]:
    barcode_height, barcode_width = barcode_ready_shape
    processed_height, processed_width = processed_shape
    scale_x = processed_width / max(barcode_width, 1)
    scale_y = processed_height / max(barcode_height, 1)
    x, y, width, height = box
    return (
        int(x * scale_x),
        int(y * scale_y),
        max(1, int(width * scale_x)),
        max(1, int(height * scale_y)),
    )


def _serialize_candidate(candidate: PriceResult) -> dict[str, object]:
    return {
        "source_type": candidate.source_type,
        "source": candidate.source,
        "product_name": candidate.product_name,
        "price": candidate.price,
        "current_price": candidate.current_price,
        "regular_price": candidate.regular_price,
        "sale_price": candidate.sale_price,
        "price_type": candidate.price_type,
        "member_only": candidate.member_only,
        "coupon_required": candidate.coupon_required,
        "promo_active": candidate.promo_active,
        "match_type": candidate.match_type,
        "confidence": candidate.confidence,
        "page_url": candidate.page_url,
        "image_url": candidate.image_url,
        "query": candidate.query,
    }


def _choose_retrieval_failure_reason(
    candidates: list[PriceResult],
    *,
    identifiers: dict[str, object],
    visual_result: dict[str, object],
    route_name: str,
    quality_blockers: list[str],
) -> str | None:
    if candidates:
        return None
    if "low_crop_quality" in quality_blockers:
        return "low_crop_quality"
    if "glare_obscures_label" in quality_blockers:
        return "glare_obscures_label"
    visual_blocker = str(visual_result.get("visual_blocker") or "").strip()
    if visual_blocker:
        return visual_blocker
    if route_name == "generic_brown_box":
        return "retrieval_disabled_by_route"
    if identifiers.get("ocr_engine") == "none":
        return "ocr_engine_unavailable"
    if not identifiers.get("upc"):
        return "barcode_not_found"
    return "no_catalog_match"


def _classify_signal_status(
    *,
    identifiers: dict[str, object],
    best_candidate: dict[str, object],
    candidates: list[PriceResult],
) -> str:
    if identifiers.get("upc"):
        return "BARCODE_MATCH"
    if candidates and float(best_candidate.get("confidence") or 0.0) >= FURTHER_ANALYSIS_CONFIDENCE:
        return "CATALOG_MATCH"
    if identifiers.get("ocr_text"):
        return "WEAK_SIGNAL"
    return "NO_SIGNAL"


def _finalize_result_state(
    *,
    initial_status: str,
    decision: dict[str, object],
    visual_support: dict[str, object],
    barcode_count: int,
    ocr_tokens: list[str],
    retrieval_failure_reason: str | None,
    visual_lookup_reason: str,
) -> tuple[str, str, str, str]:
    action = str(decision.get("action") or "skip")
    if action in {"hit", "possible"} and (barcode_count > 0 or initial_status == "CATALOG_MATCH"):
        return initial_status, "pass", "accept", str(decision.get("detail") or "evidence-backed match")

    visual_status = str(visual_support.get("visual_status") or "NONE")
    if visual_status == "STRONG_CANDIDATE" and ocr_tokens:
        return (
            "VISUAL_ASSISTED_MATCH",
            "pass",
            "accept",
            "visual lookup agreed with OCR after barcode/OCR retries failed",
        )
    if visual_status in {"CANDIDATE", "STRONG_CANDIDATE"}:
        return (
            "VISUAL_CANDIDATE",
            "fail",
            "needs_review",
            "visual lookup produced candidate matches without enough corroboration",
        )
    if initial_status == "WEAK_SIGNAL":
        return (
            "WEAK_SIGNAL",
            "fail",
            "reject",
            f"weak OCR/barcode evidence remained unresolved ({visual_lookup_reason or retrieval_failure_reason or 'no_support'})",
        )
    return (
        "NO_SIGNAL",
        "fail",
        "reject",
        f"no useful barcode/OCR/visual evidence recovered ({visual_lookup_reason or retrieval_failure_reason or 'no_support'})",
    )


def _run_visual_candidate_lookup(crop: Any) -> dict[str, object]:
    if cv2 is None or crop is None or not getattr(crop, "size", 0):
        return {
            "source": "none",
            "matches": [],
            "top_match": None,
            "rank_score": 0.0,
            "reason": "invalid_crop",
        }
    try:
        success, encoded = cv2.imencode(".jpg", crop)
    except Exception as exc:
        return {
            "source": "none",
            "matches": [],
            "top_match": None,
            "rank_score": 0.0,
            "reason": f"crop_encode_failed:{type(exc).__name__}",
        }
    if not success:
        return {
            "source": "none",
            "matches": [],
            "top_match": None,
            "rank_score": 0.0,
            "reason": "crop_encode_failed",
        }
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as handle:
            handle.write(encoded.tobytes())
            temp_path = Path(handle.name)
        return run_visual_lookup(str(temp_path))
    except Exception as exc:
        return {
            "source": "none",
            "matches": [],
            "top_match": None,
            "rank_score": 0.0,
            "reason": f"visual_lookup_failed:{type(exc).__name__}",
        }
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def _crop_has_meaningful_extraction(crop_result: dict[str, object]) -> bool:
    return bool(
        crop_result.get("upc")
        or crop_result.get("ocr_text")
        or float(crop_result.get("visual_signal_strength") or 0.0) >= 0.35
    )


def _summarize_semantic_status(
    crop_results: list[dict[str, object]],
    decisions: list[dict[str, object]],
) -> tuple[str, bool]:
    meaningful = any(_crop_has_meaningful_extraction(crop) for crop in crop_results)
    if not meaningful:
        return "stage_a_meaningful_extraction_failed", False
    has_retrieval = any(crop.get("candidate_matches") or crop.get("retrieval_failure_reason") for crop in crop_results)
    if not has_retrieval:
        return "stage_b_candidate_retrieval_failed", False
    evidence_backed = any(decision.get("action") in {"hit", "possible"} and decision.get("evidence") for decision in decisions)
    if not evidence_backed:
        return "stage_c_evidence_backed_decision_failed", False
    return "stage_c_evidence_backed_decision_passed", True


def _empty_scan_result(processed: Any, options: ScanOptions) -> dict[str, object]:
    return {
        "decisions": [{"action": "skip", "speech": "No items detected.", "evidence": ["no crop proposals were generated"]}],
        "summary_speech": "No items detected.",
        "meta": {
            "error": None,
            "source_name": options.source_name,
            "width": int(processed.shape[1]),
            "height": int(processed.shape[0]),
            "crop_count": 0,
            "day": options.day,
            "dependencies": dependency_report(),
            "semantic_stage_reached": "stage_a_meaningful_extraction_failed",
            "semantic_passed": False,
            "retrieval_mode": "blocked",
            "reference_corpus_size": len(load_reference_catalog()),
        },
        "crops": [],
        "further_analysis": [],
    }


def _error_result(
    error: str,
    *,
    source_name: str | None = None,
    dependencies: dict[str, bool] | None = None,
) -> dict[str, object]:
    speech = (
        "Scanner dependencies missing."
        if error == "missing_runtime_dependencies"
        else "Bad image."
    )
    return {
        "decisions": [{"action": "skip", "speech": speech, "evidence": [speech.lower()]}],
        "summary_speech": speech,
        "meta": {
            "error": error,
            "source_name": source_name,
            "dependencies": dependencies or dependency_report(),
            "semantic_stage_reached": "structural_invalid",
            "semantic_passed": False,
            "retrieval_mode": "blocked",
            "reference_corpus_size": len(load_reference_catalog()),
        },
        "crops": [],
        "further_analysis": [],
    }


def _collect_further_analysis_candidates(
    *,
    crop_index: int,
    scored_candidates: list[dict[str, object]],
) -> list[dict[str, object]]:
    candidates: list[dict[str, object]] = []
    for candidate in scored_candidates:
        if float(candidate["confidence"]) < FURTHER_ANALYSIS_CONFIDENCE:
            continue
        candidates.append({"crop_index": crop_index, **candidate})
    return candidates
