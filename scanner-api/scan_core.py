from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from barcode import extract_barcode_details
from confidence import choose_best_candidate
from decision import make_decision
from detector import detect_products
from glare import deskew, reduce_glare
from lookup_engine import PriceResult, parallel_lookup
from ocr_extractor import extract_identifiers
from retailer_search import search_crop_matches
from runtime import cv2, decode_image_bytes, dependency_report, numpy_available, opencv_available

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

    processed = _prepare_image(image)
    crops = detect_products(processed)
    if not crops:
        return {
            "decisions": [{"action": "skip", "speech": "No items detected."}],
            "summary_speech": "No items detected.",
            "meta": {
                "error": None,
                "source_name": options.source_name,
                "width": int(processed.shape[1]),
                "height": int(processed.shape[0]),
                "crop_count": 0,
                "day": options.day,
                "dependencies": dependency_report(),
            },
            "crops": [],
        }

    crop_results: list[dict[str, object]] = []
    top_level_decisions: list[dict[str, object]] = []
    further_analysis: list[dict[str, object]] = []
    search_limit = options.max_item_searches if options.max_item_searches is not None else len(crops)
    search_limit = max(0, min(search_limit, len(crops)))

    for index, crop in enumerate(crops):
        identifiers = extract_identifiers(crop)
        barcode = extract_barcode_details(crop)
        identifiers["upc"] = barcode["value"]
        identifiers["barcode_source"] = barcode["source"]
        lookup_candidates = await parallel_lookup(identifiers)
        retailer_candidates: list[PriceResult] = []
        if index < search_limit:
            retailer_candidates = await search_crop_matches(
                identifiers,
                crop_index=index,
                crop_count=len(crops),
            )
        all_candidates = [*lookup_candidates, *retailer_candidates]
        best_candidate, scored_candidates = choose_best_candidate(identifiers, all_candidates)
        decision = await make_decision(best_candidate, all_candidates, identifiers, options.day)
        analysis_candidates = _collect_further_analysis_candidates(
            crop_index=index,
            scored_candidates=scored_candidates,
        )
        crop_path = _dump_crop(options.dump_dir, options.source_name, index, crop)
        crop_result = {
            "crop_index": index,
            "upc": identifiers.get("upc"),
            "barcode_source": identifiers.get("barcode_source"),
            "ocr_confidence": identifiers.get("ocr_confidence"),
            "ocr_text": identifiers.get("ocr_text"),
            "crop_path": str(crop_path) if crop_path else None,
            "analysis_threshold": FURTHER_ANALYSIS_CONFIDENCE,
            "analysis_candidates": analysis_candidates,
            "candidate_matches": [
                {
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
                for candidate in all_candidates
            ],
            "best_candidate": best_candidate,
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
    return {
        "decisions": hits or [{"action": "skip", "speech": "Skip."}],
        "summary_speech": summary,
        "meta": {
            "error": None,
            "source_name": options.source_name,
            "width": int(processed.shape[1]),
            "height": int(processed.shape[0]),
            "crop_count": len(crops),
            "searched_item_count": search_limit,
            "further_analysis_count": len(further_analysis),
            "day": options.day,
            "dependencies": dependency_report(),
        },
        "crops": crop_results,
        "further_analysis": further_analysis,
    }


async def scan_image_path(path: Path, options: ScanOptions | None = None) -> dict[str, object]:
    options = options or ScanOptions(source_name=path.name)
    return await scan_image_bytes(path.read_bytes(), options)


def _dump_crop(dump_dir: Path | None, source_name: str | None, index: int, crop) -> Path | None:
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
        "decisions": [{"action": "skip", "speech": speech}],
        "summary_speech": speech,
        "meta": {
            "error": error,
            "source_name": source_name,
            "dependencies": dependencies or dependency_report(),
        },
        "crops": [],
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
