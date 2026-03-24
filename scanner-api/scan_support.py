from __future__ import annotations

from pathlib import Path
from typing import Any

from glare import deskew, reduce_glare
from lookup_engine import PriceResult
from runtime import cv2, dependency_report
from visual_retrieval import load_reference_catalog

MAX_SCAN_DIMENSION = 1600


def empty_identifiers(image: Any) -> dict[str, object]:
    height = int(image.shape[0]) if getattr(image, "shape", None) is not None else 0
    width = int(image.shape[1]) if getattr(image, "shape", None) is not None else 0
    return {
        "brand": None,
        "model": None,
        "ocr_confidence": 0.0,
        "ocr_text": "",
        "ocr_text_raw": "",
        "ocr_engine": "none",
        "ocr_useful": False,
        "ocr_blocker": "ocr_skipped_by_scan_budget",
        "image_width": width,
        "image_height": height,
    }


def dump_crop(
    dump_dir: Path | None,
    source_name: str | None,
    index: int,
    crop: Any,
) -> Path | None:
    if dump_dir is None or cv2 is None:
        return None
    dump_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(source_name or "scan").stem
    crop_path = dump_dir / f"{stem}_crop_{index}.jpg"
    cv2.imwrite(str(crop_path), crop)
    return crop_path


def prepare_image(image: Any) -> Any:
    prepared = _downscale_for_scan(image)
    return deskew(reduce_glare(prepared))


def prepare_barcode_image(image: Any) -> Any:
    return deskew(reduce_glare(image))


def merge_identifier_preferences(
    primary: dict[str, object],
    secondary: dict[str, object],
) -> dict[str, object]:
    merged = dict(primary)
    for key in (
        "brand",
        "model",
        "ocr_text",
        "ocr_text_raw",
        "ocr_engine",
        "ocr_useful",
        "ocr_blocker",
    ):
        secondary_value = secondary.get(key)
        if secondary_value not in (None, "", False):
            merged[key] = secondary_value
    merged["ocr_confidence"] = max(
        to_float(primary.get("ocr_confidence")),
        to_float(secondary.get("ocr_confidence")),
    )
    return merged


def extract_box(
    image: Any,
    box: tuple[int, int, int, int],
    *,
    extra_padding_ratio: float,
) -> Any:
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


def serialize_candidate(candidate: PriceResult) -> dict[str, object]:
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


def choose_retrieval_failure_reason(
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


def classify_signal_status(
    *,
    identifiers: dict[str, object],
    best_candidate: dict[str, object],
    candidates: list[PriceResult],
    analysis_confidence: float,
) -> str:
    if identifiers.get("upc"):
        return "BARCODE_MATCH"
    if candidates and to_float(best_candidate.get("confidence")) >= analysis_confidence:
        return "CATALOG_MATCH"
    if identifiers.get("ocr_text"):
        return "WEAK_SIGNAL"
    return "NO_SIGNAL"


def finalize_result_state(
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
    if action in {"hit", "possible"} and (
        barcode_count > 0 or initial_status == "CATALOG_MATCH"
    ):
        return (
            initial_status,
            "pass",
            "accept",
            str(decision.get("detail") or "evidence-backed match"),
        )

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
        reason = visual_lookup_reason or retrieval_failure_reason or "no_support"
        return (
            "WEAK_SIGNAL",
            "fail",
            "reject",
            f"weak OCR/barcode evidence remained unresolved ({reason})",
        )
    reason = visual_lookup_reason or retrieval_failure_reason or "no_support"
    return (
        "NO_SIGNAL",
        "fail",
        "reject",
        f"no useful barcode/OCR/visual evidence recovered ({reason})",
    )


def empty_retailer_lookup() -> dict[str, object]:
    return {
        "top_match": None,
        "alternative_matches": [],
        "providers_checked": [],
        "cache_hit": False,
        "lookup_path": [],
        "raw_provider_summaries": [],
        "price_results": [],
        "attempted": False,
        "eligible": False,
        "query": None,
        "skipped_reason": None,
    }


def extract_retailer_price_results(payload: dict[str, object]) -> list[PriceResult]:
    items = payload.get("price_results")
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, PriceResult)]


def merge_retailer_lookup(
    current: dict[str, object],
    new: dict[str, object],
) -> dict[str, object]:
    merged = empty_retailer_lookup()
    current_providers = _as_str_list(current.get("providers_checked"))
    new_providers = _as_str_list(new.get("providers_checked"))
    merged["providers_checked"] = list(
        dict.fromkeys(
            [
                *current_providers,
                *new_providers,
            ]
        )
    )
    merged["cache_hit"] = bool(current.get("cache_hit")) or bool(new.get("cache_hit"))
    merged["attempted"] = bool(current.get("attempted")) or bool(new.get("attempted"))
    merged["eligible"] = bool(current.get("eligible")) or bool(new.get("eligible"))
    merged["query"] = current.get("query") or new.get("query")
    current_lookup_path = _as_str_list(current.get("lookup_path"))
    new_lookup_path = _as_str_list(new.get("lookup_path"))
    merged["lookup_path"] = [
        *current_lookup_path,
        *new_lookup_path,
    ]
    current_summaries = _as_dict_list(current.get("raw_provider_summaries"))
    new_summaries = _as_dict_list(new.get("raw_provider_summaries"))
    merged["raw_provider_summaries"] = [
        *current_summaries,
        *new_summaries,
    ]
    current_price_results = _as_price_result_list(current.get("price_results"))
    new_price_results = _as_price_result_list(new.get("price_results"))
    combined_price_results = [
        *current_price_results,
        *new_price_results,
    ]
    merged["price_results"] = dedupe_price_results(combined_price_results)

    candidates: list[dict[str, object]] = []
    for source in (current, new):
        top_match = source.get("top_match")
        if isinstance(top_match, dict):
            candidates.append(top_match)
        alternatives = source.get("alternative_matches")
        if isinstance(alternatives, list):
            candidates.extend(item for item in alternatives if isinstance(item, dict))
    candidates.sort(key=lambda item: to_float(item.get("confidence")), reverse=True)
    if candidates:
        merged["top_match"] = candidates[0]
        merged["alternative_matches"] = candidates[1:4]
    skipped_reason = current.get("skipped_reason") or new.get("skipped_reason")
    merged["skipped_reason"] = (
        str(skipped_reason) if isinstance(skipped_reason, str) and skipped_reason else None
    )
    return merged


def dedupe_price_results(results: list[PriceResult]) -> list[PriceResult]:
    deduped: list[PriceResult] = []
    seen: set[tuple[str, str, str | None]] = set()
    for item in results:
        key = (item.source, item.product_name, item.page_url)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def promote_external_visual_candidate(
    visual_result: dict[str, object],
    visual_lookup_result: dict[str, object] | None,
) -> dict[str, object]:
    if not isinstance(visual_lookup_result, dict):
        return visual_result

    matches = visual_lookup_result.get("matches")
    if not isinstance(matches, list) or not matches:
        return visual_result

    source = str(visual_lookup_result.get("source") or "").strip() or "external_visual"
    top_match = str(visual_lookup_result.get("top_match") or "").strip()
    signal_strength = max(
        to_float(visual_result.get("visual_signal_strength")),
        to_float(visual_lookup_result.get("confidence") or visual_lookup_result.get("rank_score")),
    )
    if signal_strength <= 0.0:
        return visual_result

    promoted_candidates: list[dict[str, object]] = []
    for match in matches[:5]:
        if not isinstance(match, dict):
            continue
        title = " ".join(str(match.get("title") or "").split())
        if not title:
            continue
        promoted_candidates.append(
            {
                "product_id": None,
                "product_name": title,
                "similarity": to_float(match.get("confidence") or match.get("rank_score")),
                "source": source,
                "image_path": match.get("thumbnail"),
                "metadata": {
                    "link": match.get("link"),
                    "rank": match.get("rank"),
                    "provider_reason": visual_lookup_result.get("reason"),
                },
            }
        )

    if not promoted_candidates:
        return visual_result

    best_candidate = promoted_candidates[0]
    merged = dict(visual_result)
    merged["visual_candidates"] = promoted_candidates
    merged["visual_signal_strength"] = round(signal_strength, 3)
    merged["best_visual_candidate"] = best_candidate
    merged["visual_blocker"] = None
    merged["retrieval_mode"] = "live"
    merged["retrieval_failure_reason"] = None
    if not merged.get("reference_corpus_size"):
        merged["reference_corpus_size"] = 0
    if top_match:
        merged["visual_top_match"] = top_match
    return merged


def marketplace_skip_reason(
    *,
    crop_index: int,
    search_limit: int,
    route_name: str,
) -> str | None:
    if crop_index >= search_limit:
        return "search_limit_reached"
    if route_name == "generic_brown_box":
        return "retrieval_disabled_by_route"
    return None


def set_retailer_skip_reason(
    payload: dict[str, object],
    *,
    skipped_reason: str | None,
) -> dict[str, object]:
    updated = dict(payload)
    if skipped_reason is None:
        updated["eligible"] = True
        updated["skipped_reason"] = None
        return updated
    updated["eligible"] = False
    updated["skipped_reason"] = skipped_reason
    return updated


def summarize_semantic_status(
    crop_results: list[dict[str, object]],
    decisions: list[dict[str, object]],
) -> tuple[str, bool]:
    meaningful = any(_crop_has_meaningful_extraction(crop) for crop in crop_results)
    if not meaningful:
        return "stage_a_meaningful_extraction_failed", False
    has_retrieval = any(
        crop.get("candidate_matches") or crop.get("retrieval_failure_reason")
        for crop in crop_results
    )
    if not has_retrieval:
        return "stage_b_candidate_retrieval_failed", False
    evidence_backed = any(
        decision.get("action") in {"hit", "possible"} and decision.get("evidence")
        for decision in decisions
    )
    if not evidence_backed:
        return "stage_c_evidence_backed_decision_failed", False
    return "stage_c_evidence_backed_decision_passed", True


def empty_scan_result(processed: Any, options: Any) -> dict[str, object]:
    return {
        "decisions": [
            {
                "action": "skip",
                "speech": "No items detected.",
                "evidence": ["no crop proposals were generated"],
            }
        ],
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


def error_result(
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


def collect_further_analysis_candidates(
    *,
    crop_index: int,
    scored_candidates: list[dict[str, object]],
    analysis_confidence: float,
) -> list[dict[str, object]]:
    candidates: list[dict[str, object]] = []
    for candidate in scored_candidates:
        if to_float(candidate["confidence"]) < analysis_confidence:
            continue
        candidates.append({"crop_index": crop_index, **candidate})
    return candidates


def to_float(value: object) -> float:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return 0.0


def _crop_has_meaningful_extraction(crop_result: dict[str, object]) -> bool:
    return bool(
        crop_result.get("upc")
        or crop_result.get("ocr_text")
        or to_float(crop_result.get("visual_signal_strength")) >= 0.35
    )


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


def _as_str_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _as_dict_list(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _as_price_result_list(value: object) -> list[PriceResult]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, PriceResult)]
