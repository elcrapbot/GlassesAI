from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from scan_core import ScanOptions, scan_image_path

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the scanner against a file or folder and save comparable benchmark artifacts"
    )
    parser.add_argument("input_path", type=Path, help="Image file or directory of images")
    parser.add_argument("--output-dir", type=Path, default=Path("benchmark-results"))
    parser.add_argument("--day", default="default")
    parser.add_argument(
        "--dump-crops", action="store_true", help="Dump crop images under the output directory"
    )
    args = parser.parse_args()

    input_path = args.input_path.expanduser().resolve()
    images = discover_images(input_path)
    if not images:
        raise SystemExit(f"no images found under {input_path}")

    output_dir = args.output_dir.expanduser().resolve()
    results_dir = output_dir / "results"
    crops_dir = output_dir / "crops"
    results_dir.mkdir(parents=True, exist_ok=True)
    if args.dump_crops:
        crops_dir.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, object]] = []
    for image_path in images:
        artifact_name = build_artifact_name(image_path, input_root=input_path)
        dump_dir = crops_dir / artifact_name if args.dump_crops else None
        result = asyncio.run(
            scan_image_path(
                image_path,
                ScanOptions(day=args.day, dump_dir=dump_dir, source_name=image_path.name),
            )
        )
        (results_dir / f"{artifact_name}.json").write_text(
            json.dumps(result, indent=2),
            encoding="utf-8",
        )
        rows.append(summarize_result(image_path, result))

    summary = {
        "input_path": str(input_path),
        "image_count": len(images),
        "rows": rows,
        "aggregate": aggregate_rows(rows),
    }
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (output_dir / "summary.tsv").write_text(render_summary_tsv(rows), encoding="utf-8")
    print(json.dumps(summary["aggregate"], indent=2))


def discover_images(input_path: Path) -> list[Path]:
    if input_path.is_file():
        return [input_path] if input_path.suffix.lower() in IMAGE_SUFFIXES else []
    if not input_path.is_dir():
        return []
    return sorted(
        path
        for path in input_path.rglob("*")
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    )


def build_artifact_name(image_path: Path, *, input_root: Path) -> str:
    base_root = input_root if not input_root.suffix else input_root.parent
    try:
        relative = image_path.relative_to(base_root)
    except ValueError:
        relative = image_path.name
    if isinstance(relative, Path):
        text = relative.as_posix()
    else:
        text = str(relative)
    normalized = text.replace("/", "__").replace("\\", "__").replace(".", "_")
    return normalized or image_path.stem


def summarize_result(image_path: Path, result: dict[str, object]) -> dict[str, object]:
    meta = result.get("meta") if isinstance(result.get("meta"), dict) else {}
    crops = result.get("crops") if isinstance(result.get("crops"), list) else []
    decisions = result.get("decisions") if isinstance(result.get("decisions"), list) else []
    top_decision = decisions[0] if decisions and isinstance(decisions[0], dict) else {}

    useful_ocr_crops = 0
    barcode_hits = 0
    brand_hits = 0
    model_hits = 0
    marketplace_attempts = 0
    marketplace_hits = 0
    visual_candidate_crops = 0
    useful_identifier_crops = 0
    blocker_counts: dict[str, int] = {}

    for crop in crops:
        if not isinstance(crop, dict):
            continue
        if crop.get("ocr_text"):
            useful_ocr_crops += 1
        if (
            crop.get("upc")
            or crop.get("brand")
            or crop.get("model")
            or crop.get("identifier_phrase")
        ):
            useful_identifier_crops += 1
        if crop.get("upc"):
            barcode_hits += 1
        if crop.get("brand"):
            brand_hits += 1
        if crop.get("model"):
            model_hits += 1
        retailer_lookup = crop.get("retailer_lookup")
        if isinstance(retailer_lookup, dict):
            if retailer_lookup.get("attempted"):
                marketplace_attempts += 1
            if retailer_lookup.get("top_match"):
                marketplace_hits += 1
        if crop.get("best_visual_candidate"):
            visual_candidate_crops += 1
        blocker = crop.get("retrieval_failure_reason")
        if blocker:
            blocker_text = str(blocker)
            blocker_counts[blocker_text] = blocker_counts.get(blocker_text, 0) + 1

    row = {
        "filename": image_path.name,
        "error": meta.get("error"),
        "crop_count": _to_int(meta.get("crop_count")),
        "searched_item_count": _to_int(meta.get("searched_item_count")),
        "configured_search_limit": _to_int(meta.get("configured_search_limit")),
        "marketplace_search_eligible_count": _to_int(meta.get("marketplace_search_eligible_count")),
        "retrieval_mode": meta.get("retrieval_mode"),
        "semantic_stage_reached": meta.get("semantic_stage_reached"),
        "semantic_passed": bool(meta.get("semantic_passed")),
        "top_action": top_decision.get("action"),
        "summary_speech": result.get("summary_speech"),
        "useful_ocr_crops": useful_ocr_crops,
        "barcode_hits": barcode_hits,
        "brand_hits": brand_hits,
        "model_hits": model_hits,
        "marketplace_attempts": marketplace_attempts,
        "marketplace_hits": marketplace_hits,
        "visual_candidate_crops": visual_candidate_crops,
        "useful_identifier_crops": useful_identifier_crops,
        "top_retrieval_blocker": max(blocker_counts, key=blocker_counts.get)
        if blocker_counts
        else "",
    }
    row["failure_class"] = classify_failure(row)
    return row


def aggregate_rows(rows: list[dict[str, object]]) -> dict[str, object]:
    totals = {
        "image_count": len(rows),
        "error_count": 0,
        "semantic_pass_count": 0,
        "images_with_barcode": 0,
        "images_with_useful_ocr": 0,
        "images_with_marketplace_attempt": 0,
        "images_with_marketplace_hit": 0,
        "images_with_visual_candidate": 0,
        "images_with_useful_identifier": 0,
        "top_action_hit_count": 0,
        "top_action_possible_count": 0,
        "top_action_skip_count": 0,
        "failure_class_counts": {},
    }
    for row in rows:
        if row.get("error"):
            totals["error_count"] += 1
        if row.get("semantic_passed"):
            totals["semantic_pass_count"] += 1
        if _to_int(row.get("barcode_hits")) > 0:
            totals["images_with_barcode"] += 1
        if _to_int(row.get("useful_ocr_crops")) > 0:
            totals["images_with_useful_ocr"] += 1
        if _to_int(row.get("marketplace_attempts")) > 0:
            totals["images_with_marketplace_attempt"] += 1
        if _to_int(row.get("marketplace_hits")) > 0:
            totals["images_with_marketplace_hit"] += 1
        if _to_int(row.get("visual_candidate_crops")) > 0:
            totals["images_with_visual_candidate"] += 1
        if _to_int(row.get("useful_identifier_crops")) > 0:
            totals["images_with_useful_identifier"] += 1
        action = str(row.get("top_action") or "")
        if action == "hit":
            totals["top_action_hit_count"] += 1
        elif action == "possible":
            totals["top_action_possible_count"] += 1
        elif action == "skip":
            totals["top_action_skip_count"] += 1
        failure_class = str(row.get("failure_class") or classify_failure(row))
        if failure_class:
            failure_counts = totals["failure_class_counts"]
            assert isinstance(failure_counts, dict)
            failure_counts[failure_class] = int(failure_counts.get(failure_class, 0)) + 1
    return totals


def render_summary_tsv(rows: list[dict[str, object]]) -> str:
    headers = [
        "filename",
        "error",
        "crop_count",
        "searched_item_count",
        "configured_search_limit",
        "marketplace_search_eligible_count",
        "retrieval_mode",
        "semantic_stage_reached",
        "semantic_passed",
        "top_action",
        "useful_ocr_crops",
        "barcode_hits",
        "brand_hits",
        "model_hits",
        "marketplace_attempts",
        "marketplace_hits",
        "visual_candidate_crops",
        "useful_identifier_crops",
        "top_retrieval_blocker",
        "failure_class",
        "summary_speech",
    ]
    lines = ["\t".join(headers)]
    for row in rows:
        lines.append("\t".join(_tsv_value(row.get(header)) for header in headers))
    return "\n".join(lines) + "\n"


def _tsv_value(value: object) -> str:
    if value is None:
        return ""
    return str(value).replace("\t", " ").replace("\n", " ")


def _to_int(value: object) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def classify_failure(row: dict[str, object]) -> str:
    if row.get("error"):
        return "runtime_gap"
    if str(row.get("top_action") or "") in {"hit", "possible"}:
        return "resolved"
    if _to_int(row.get("barcode_hits")) == 0 and _to_int(row.get("useful_ocr_crops")) == 0:
        return "barcode_ocr_gap"
    if (
        _to_int(row.get("barcode_hits")) == 0
        and _to_int(row.get("brand_hits")) == 0
        and _to_int(row.get("model_hits")) == 0
    ):
        return "ocr_gap"
    if (
        _to_int(row.get("marketplace_attempts")) == 0
        and str(row.get("retrieval_mode") or "") != "live"
    ):
        return "retrieval_gap"
    return "decision_gap"


if __name__ == "__main__":
    main()
