from __future__ import annotations

try:
    from dotenv import find_dotenv, load_dotenv

    load_dotenv(find_dotenv())
except Exception:
    pass

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from barcode import extract_barcode_candidate_regions, extract_barcode_details
from confidence import choose_best_candidate
from decision import make_decision
from detector import CropProposal, propose_crops
from evidence import build_decision_evidence
from llm_judge import JudgeCallResult, judge_selection
from lookup_engine import PriceResult as _PriceResult
from ocr_extractor import extract_identifiers
from quality import assess_crop_quality
from retrieval_router import apply_judge_selection_decision, retrieve_candidates
from routing import classify_crop_type
from runtime import (
    cv2,
    decode_image_bytes,
    dependency_report,
    numpy_available,
    opencv_available,
)
from scan_support import (
    choose_retrieval_failure_reason,
    classify_signal_status,
    collect_further_analysis_candidates,
    dedupe_price_results,
    dump_crop,
    empty_identifiers,
    empty_retailer_lookup,
    empty_scan_result,
    error_result,
    extract_box,
    finalize_result_state,
    marketplace_skip_reason,
    merge_identifier_preferences,
    merge_retailer_lookup,
    prepare_barcode_image,
    prepare_image,
    serialize_candidate,
    set_retailer_skip_reason,
    summarize_semantic_status,
    to_float,
)
from visual_fusion import compute_visual_support, tokenize
from visual_retrieval import load_reference_catalog

FURTHER_ANALYSIS_CONFIDENCE = 0.6
VISUAL_LOOKUP_MIN_OCR_CONFIDENCE = 0.45
VISUAL_LOOKUP_MIN_DETECTION_PRIORITY = 0.2
VISUAL_LOOKUP_MIN_QUALITY_SCORE = 0.35
MAX_OCR_CROPS_PER_SCAN = 2


@dataclass(slots=True)
class ScanOptions:
    day: str = "default"
    dump_dir: Path | None = None
    source_name: str | None = None
    max_item_searches: int | None = None


# Compatibility aliases for tests and external patch points that still target scan_core.
PriceResult = _PriceResult
_prepare_barcode_image = prepare_barcode_image
_prepare_image = prepare_image
_extract_box = extract_box
_empty_retailer_lookup = empty_retailer_lookup


async def scan_image_bytes(raw: bytes, options: ScanOptions | None = None) -> dict[str, object]:
    options = options or ScanOptions()
    if not numpy_available or not opencv_available:
        return error_result(
            "missing_runtime_dependencies",
            dependencies=dependency_report(),
            source_name=options.source_name,
        )

    image = decode_image_bytes(raw)
    if image is None:
        return error_result("decode_failed", source_name=options.source_name)

    barcode_ready = _prepare_barcode_image(image)
    processed = _prepare_image(image)
    proposals = _merge_proposals_with_barcode_regions(processed, barcode_ready)
    if not proposals:
        return empty_scan_result(processed, options)

    crop_results: list[dict[str, object]] = []
    top_level_decisions: list[dict[str, object]] = []
    further_analysis: list[dict[str, object]] = []
    search_limit = (
        options.max_item_searches if options.max_item_searches is not None else len(proposals)
    )
    search_limit = max(0, min(search_limit, len(proposals)))
    marketplace_attempt_count = 0
    marketplace_eligible_count = 0
    ocr_crops_used = 0
    reference_corpus = load_reference_catalog()
    retrieval_modes: set[str] = set()
    for index, proposal in enumerate(proposals):
        crop = proposal.crop
        quality = assess_crop_quality(crop, crop_box=proposal.box)
        padded_crop = _extract_box(processed, proposal.box, extra_padding_ratio=0.1)
        whole_image_barcode = processed if index < 2 else None
        barcode = _resolve_barcode(crop, padded_crop=padded_crop, whole_image=whole_image_barcode)
        should_run_ocr = ocr_crops_used < MAX_OCR_CROPS_PER_SCAN and (
            proposal.source != "barcode_detector" or not barcode.get("value")
        )
        identifiers = empty_identifiers(crop)
        if should_run_ocr:
            identifiers = extract_identifiers(crop)
            ocr_crops_used += 1
        if should_run_ocr and not identifiers.get("ocr_useful") and getattr(padded_crop, "size", 0):
            padded_identifiers = extract_identifiers(padded_crop)
            if padded_identifiers.get("ocr_useful"):
                identifiers = merge_identifier_preferences(identifiers, padded_identifiers)
        identifiers["upc"] = barcode["value"]
        identifiers["barcode_source"] = barcode["source"]
        identifiers["quality_blockers"] = list(quality.blockers)
        identifiers["crop_quality_score"] = quality.quality_score
        identifiers["blur_score"] = quality.blur_score
        identifiers["glare_score"] = quality.glare_score

        route = classify_crop_type(
            crop, quality=quality, ocr_hint=str(identifiers.get("ocr_text_raw") or "")
        )
        router_result = await retrieve_candidates(
            _encode_crop_bytes(crop),
            {
                "crop_index": index,
                "crop_count": len(proposals),
                "crop_type": route.crop_type,
                "quality_score": quality.quality_score,
                "search_limit": search_limit,
            },
            identifiers,
            barcode,
        )
        judge_debug = _judge_invocation_debug(router_result, identifiers=identifiers)
        if judge_debug["judge_called"]:
            judge_result = await judge_selection(
                identifiers=identifiers,
                router_result=router_result,
            )
            judge_debug = _judge_debug_from_result(judge_result)
            router_result = apply_judge_selection_decision(
                router_result,
                identifiers=identifiers,
                judge_output=judge_result.output,
                judge_debug=judge_debug,
            )
        else:
            router_result = apply_judge_selection_decision(
                router_result,
                identifiers=identifiers,
                judge_output=None,
                judge_debug=judge_debug,
            )
        visual_result = (
            router_result.get("visual_result")
            if isinstance(router_result.get("visual_result"), dict)
            else {
                "visual_candidates": [],
                "visual_signal_strength": 0.0,
                "best_visual_candidate": None,
                "visual_blocker": None,
                "retrieval_mode": "disabled",
            }
        )
        identifiers["visual_signal_strength"] = to_float(
            visual_result.get("visual_signal_strength")
        )

        retailer_lookup = set_retailer_skip_reason(
            _empty_retailer_lookup(),
            skipped_reason=marketplace_skip_reason(
                crop_index=index,
                search_limit=search_limit,
                route_name=route.crop_type,
            ),
        )
        if isinstance(router_result.get("retailer_lookup"), dict):
            retailer_lookup = merge_retailer_lookup(
                retailer_lookup,
                router_result["retailer_lookup"],
            )

        all_candidates = dedupe_price_results(
            list(router_result.get("price_results") or [])
        )
        best_candidate, scored_candidates = choose_best_candidate(identifiers, all_candidates)
        judge_override = _judge_selection_override(router_result)
        best_candidate = _best_candidate_after_judge_override(
            best_candidate,
            judge_override=judge_override,
        )
        ocr_tokens = tokenize(identifiers.get("ocr_text_raw") or identifiers.get("ocr_text"))
        barcode_count = 1 if identifiers.get("upc") else 0
        status_before_visual = classify_signal_status(
            identifiers=identifiers,
            best_candidate=best_candidate,
            candidates=all_candidates,
            analysis_confidence=FURTHER_ANALYSIS_CONFIDENCE,
        )
        status_before_visual = _status_before_visual_after_judge_override(
            status_before_visual,
            judge_override=judge_override,
        )
        visual_lookup_result = (
            router_result.get("visual_lookup")
            if isinstance(router_result.get("visual_lookup"), dict)
            else None
        )
        retry_triggered = visual_lookup_result is not None
        visual_support = compute_visual_support(visual_lookup_result, ocr_tokens, barcode_count)
        visual_lookup_reason = str(
            (visual_lookup_result or {}).get("reason")
            or visual_result.get("visual_blocker")
            or "not_run"
        )
        identifiers["visual_support_score"] = visual_support["support_score"]
        identifiers["visual_support_status"] = visual_support["visual_status"]
        identifiers["visual_agreement_count"] = len(visual_support["agreement_tokens"])
        if bool(retailer_lookup.get("eligible")):
            marketplace_eligible_count += 1
        if bool(retailer_lookup.get("attempted")):
            marketplace_attempt_count += 1
        retrieval_modes.add(str(visual_result.get("retrieval_mode") or "blocked"))

        retrieval_failure_reason = choose_retrieval_failure_reason(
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
        status, validation, review_decision, reason = finalize_result_state(
            initial_status=status_before_visual,
            decision=decision,
            visual_support=visual_support,
            barcode_count=barcode_count,
            ocr_tokens=ocr_tokens,
            retrieval_failure_reason=retrieval_failure_reason,
            visual_lookup_reason=visual_lookup_reason,
        )
        status, validation, review_decision, reason = _finalize_after_judge_override(
            status=status,
            validation=validation,
            review_decision=review_decision,
            reason=reason,
            judge_override=judge_override,
        )
        analysis_candidates = collect_further_analysis_candidates(
            crop_index=index,
            scored_candidates=scored_candidates,
            analysis_confidence=FURTHER_ANALYSIS_CONFIDENCE,
        )
        crop_path = dump_crop(options.dump_dir, options.source_name, index, crop)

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
            "brand": identifiers.get("brand"),
            "model": identifiers.get("model"),
            "identifier_phrase": identifiers.get("identifier_phrase"),
            "ocr_keywords": identifiers.get("ocr_keywords"),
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
            "candidate_matches": [serialize_candidate(candidate) for candidate in all_candidates],
            "best_candidate": best_candidate,
            "retrieval_failure_reason": retrieval_failure_reason,
            "decision_evidence": decision_evidence,
            "route_reason": route.route_reason,
            "selected_candidate_index": router_result.get("selected_candidate_index"),
            "visual_lookup": visual_lookup_result,
            "retailer_lookup": retailer_lookup,
            "visual_support": visual_support,
            "retrieval_router": {
                "status": router_result.get("status"),
                "selection_decision": router_result.get("selection_decision"),
                "selected_candidate_index": router_result.get("selected_candidate_index"),
                "strategy_order": router_result.get("strategy_order"),
                "retailer_inference": router_result.get("retailer_inference"),
                "query_variants": router_result.get("query_variants"),
                "extracted_evidence": router_result.get("extracted_evidence"),
                "evidence": router_result.get("evidence"),
                "errors": router_result.get("errors"),
                "conflict_flags": router_result.get("conflict_flags"),
                "confidence_band": router_result.get("confidence_band"),
                "confidence_band_reasoning": router_result.get("confidence_band_reasoning"),
                "debug_trace": router_result.get("debug_trace"),
            },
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
    semantic_stage_reached, semantic_passed = summarize_semantic_status(
        crop_results, top_level_decisions
    )

    return {
        "decisions": hits
        or [
            {
                "action": "skip",
                "speech": "Skip.",
                "evidence": ["no evidence-backed hit or possible decision was produced"],
            }
        ],
        "summary_speech": summary,
        "meta": {
            "error": None,
            "source_name": options.source_name,
            "width": int(processed.shape[1]),
            "height": int(processed.shape[0]),
            "crop_count": len(proposals),
            "searched_item_count": marketplace_attempt_count,
            "configured_search_limit": search_limit,
            "marketplace_search_eligible_count": marketplace_eligible_count,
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


def _judge_invocation_debug(
    router_result: dict[str, object],
    *,
    identifiers: dict[str, object],
) -> dict[str, object]:
    candidates = router_result.get("candidates")
    candidate_list = candidates if isinstance(candidates, list) else []
    selection_decision = router_result.get("selection_decision")
    selection = selection_decision if isinstance(selection_decision, dict) else {}
    confidence_band = str(
        router_result.get("confidence_band") or selection.get("confidence_band") or "unresolved"
    )
    conflict_flags = router_result.get("conflict_flags")
    conflicts = conflict_flags if isinstance(conflict_flags, dict) else {}
    top_candidate = candidate_list[0] if candidate_list else {}

    if not candidate_list:
        return _judge_debug(reason="no_candidates", judge_called=False)
    if (
        identifiers.get("upc")
        and isinstance(top_candidate, dict)
        and str(top_candidate.get("match_type") or "") == "barcode"
    ):
        return _judge_debug(reason="exact_barcode_match", judge_called=False)
    if confidence_band == "high" and str(selection.get("decision") or "") == "select_candidate":
        return _judge_debug(reason="high_confidence_router_result", judge_called=False)

    should_call = (
        confidence_band == "low"
        or str(selection.get("decision") or "") == "unresolved"
        or any(bool(flagged) for flagged in conflicts.values())
        or bool(conflicts.get("near_tied_identities"))
    )
    if not should_call:
        return _judge_debug(reason="router_result_not_ambiguous", judge_called=False)
    return _judge_debug(reason="judge_triggered", judge_called=True)


def _judge_debug_from_result(result: JudgeCallResult) -> dict[str, object]:
    payload = _judge_debug(reason=result.reason, judge_called=result.called)
    if result.provider:
        payload["provider"] = result.provider
    if result.error:
        payload["error"] = result.error
    return payload


def _judge_debug(*, reason: str, judge_called: bool) -> dict[str, object]:
    return {
        "judge_considered": True,
        "judge_called": judge_called,
        "judge_applied": False,
        "reason": reason,
    }


def _judge_selection_override(router_result: dict[str, object]) -> dict[str, object]:
    debug_trace = router_result.get("debug_trace")
    judge_merge = (
        debug_trace.get("judge_merge")
        if isinstance(debug_trace, dict) and isinstance(debug_trace.get("judge_merge"), dict)
        else {}
    )
    if not bool(judge_merge.get("judge_applied")):
        return {
            "applied": False,
            "decision": None,
            "confidence_band": None,
            "selected_candidate": None,
        }
    selection_decision = router_result.get("selection_decision")
    selection = selection_decision if isinstance(selection_decision, dict) else {}
    candidates = router_result.get("candidates")
    candidate_list = candidates if isinstance(candidates, list) else []
    selected_candidate = None
    selected_candidate_index = selection.get("selected_candidate_index")
    if (
        str(selection.get("decision") or "") == "select_candidate"
        and isinstance(selected_candidate_index, int)
        and 0 <= selected_candidate_index < len(candidate_list)
    ):
        candidate = candidate_list[selected_candidate_index]
        if isinstance(candidate, dict):
            selected_candidate = candidate
    return {
        "applied": True,
        "decision": str(selection.get("decision") or "unresolved"),
        "confidence_band": str(selection.get("confidence_band") or "unresolved"),
        "selected_candidate": selected_candidate,
    }


def _best_candidate_from_router_candidate(
    candidate: dict[str, object],
    *,
    confidence_band: str | None,
) -> dict[str, object]:
    price_value = to_float(
        candidate.get("representative_price")
        if candidate.get("representative_price") is not None
        else candidate.get("price")
    )
    return {
        "confidence": to_float(candidate.get("confidence")),
        "estimated_value": price_value,
        "product_name": candidate.get("title"),
        "best_source": candidate.get("source"),
        "match_type": candidate.get("match_type"),
        "source_type": candidate.get("source_type"),
        "page_url": candidate.get("product_url"),
        "image_url": candidate.get("image_url"),
        "query": candidate.get("query"),
        "candidate_confidence": candidate.get("confidence"),
        "current_price": candidate.get("price"),
        "regular_price": None,
        "sale_price": None,
        "price_type": "current" if price_value > 0 else "unknown",
        "member_only": False,
        "coupon_required": False,
        "promo_active": None,
        "confidence_band": confidence_band,
    }


def _best_candidate_after_judge_override(
    best_candidate: dict[str, object],
    *,
    judge_override: dict[str, object],
) -> dict[str, object]:
    if not judge_override["applied"]:
        return best_candidate
    selected_candidate = judge_override["selected_candidate"]
    if isinstance(selected_candidate, dict):
        return _best_candidate_from_router_candidate(
            selected_candidate,
            confidence_band=judge_override["confidence_band"],
        )
    if judge_override["decision"] == "unresolved":
        return _empty_best_candidate()
    return best_candidate


def _status_before_visual_after_judge_override(
    status_before_visual: str,
    *,
    judge_override: dict[str, object],
) -> str:
    if not judge_override["applied"]:
        return status_before_visual
    if judge_override["decision"] == "unresolved":
        return "unresolved"
    if judge_override["confidence_band"] == "high":
        return "CATALOG_MATCH"
    if status_before_visual == "NO_SIGNAL":
        return "WEAK_SIGNAL"
    return status_before_visual


def _finalize_after_judge_override(
    *,
    status: str,
    validation: str,
    review_decision: str,
    reason: str,
    judge_override: dict[str, object],
) -> tuple[str, str, str, str]:
    if not (judge_override["applied"] and judge_override["decision"] == "unresolved"):
        return status, validation, review_decision, reason
    return (
        "unresolved",
        "fail",
        "needs_review",
        "judge left crop unresolved after ambiguous retrieval evidence",
    )


def _empty_best_candidate() -> dict[str, object]:
    return {
        "confidence": 0.0,
        "estimated_value": 0.0,
        "product_name": None,
        "best_source": None,
        "match_type": None,
        "source_type": None,
        "page_url": None,
        "image_url": None,
        "query": None,
        "candidate_confidence": 0.0,
        "current_price": None,
        "regular_price": None,
        "sale_price": None,
        "price_type": "unknown",
        "member_only": False,
        "coupon_required": False,
        "promo_active": None,
        "confidence_band": "unresolved",
    }


async def scan_image_path(path: Path, options: ScanOptions | None = None) -> dict[str, object]:
    options = options or ScanOptions(source_name=path.name)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return error_result("missing_input_file", source_name=options.source_name)
    except OSError:
        return error_result("unreadable_input_file", source_name=options.source_name)
    return await scan_image_bytes(raw, options)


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


def _merge_proposals_with_barcode_regions(processed: Any, barcode_ready: Any) -> list[CropProposal]:
    proposals = list(propose_crops(processed))
    barcode_regions = extract_barcode_candidate_regions(barcode_ready)
    seen = {proposal.box for proposal in proposals}
    for box, crop in barcode_regions:
        normalized_box = _normalize_box_for_processed(
            box, barcode_ready_shape=barcode_ready.shape[:2], processed_shape=processed.shape[:2]
        )
        if normalized_box in seen:
            continue
        seen.add(normalized_box)
        proposals.insert(
            0, CropProposal(box=normalized_box, crop=crop, source="barcode_detector", priority=1.0)
        )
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

def _encode_crop_bytes(crop: Any) -> bytes:
    if cv2 is None or crop is None or not getattr(crop, "size", 0):
        return b""
    try:
        success, encoded = cv2.imencode(".jpg", crop)
    except Exception:
        return b""
    if not success:
        return b""
    return encoded.tobytes()


def _should_run_visual_lookup(
    *,
    proposal: CropProposal,
    quality_score: float,
    identifiers: dict[str, object],
) -> bool:
    ocr_confidence = to_float(identifiers.get("ocr_confidence"))
    if ocr_confidence >= VISUAL_LOOKUP_MIN_OCR_CONFIDENCE:
        return True
    detection_priority = to_float(getattr(proposal, "priority", 0.0))
    return (
        detection_priority >= VISUAL_LOOKUP_MIN_DETECTION_PRIORITY
        and quality_score >= VISUAL_LOOKUP_MIN_QUALITY_SCORE
    )
