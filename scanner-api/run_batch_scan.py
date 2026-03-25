from __future__ import annotations

"""Batch-run the scanner over a directory of local images."""

import argparse
import json
import os
from pathlib import Path

from dotenv import find_dotenv, load_dotenv
from scan_core import ScanOptions, scan_image_path

load_dotenv(find_dotenv())

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")


def _resolve_image_dir(project_root: Path, image_dir_arg: str | None = None) -> Path:
    image_dir = Path(image_dir_arg).expanduser() if image_dir_arg else project_root / "photos"
    if image_dir.is_dir():
        return image_dir
    raise FileNotFoundError(f"No image directory found at {image_dir}.")


def _crop_judge_counters(crop: dict[str, object]) -> tuple[int, int, int]:
    retrieval_router = crop.get("retrieval_router")
    debug_trace = (
        retrieval_router.get("debug_trace")
        if isinstance(retrieval_router, dict) and isinstance(retrieval_router.get("debug_trace"), dict)
        else {}
    )
    judge_merge = (
        debug_trace.get("judge_merge")
        if isinstance(debug_trace.get("judge_merge"), dict)
        else {}
    )
    return (
        int(bool(judge_merge.get("judge_called"))),
        int(bool(judge_merge.get("judge_applied"))),
        int(str(crop.get("status") or "") == "unresolved"),
    )


def main(argv: list[str] | None = None) -> None:
    import asyncio

    parser = argparse.ArgumentParser(description="Run scanner batch scans over an image directory")
    parser.add_argument("image_dir", nargs="?", default=None)
    args = parser.parse_args(argv)

    project_root = Path(__file__).resolve().parents[1]
    image_dir = _resolve_image_dir(project_root, args.image_dir)
    output_dir = project_root / "batch_outputs"
    output_dir.mkdir(exist_ok=True)

    env = os.environ.copy()
    env["RETRIEVAL_ROUTER_DEBUG"] = "1"

    images = sorted(
        path for path in image_dir.iterdir() if path.is_file() and path.suffix.lower() in IMAGE_EXTS
    )
    batch_records: list[dict[str, object]] = []
    total_crops = 0
    judge_called = 0
    judge_applied = 0
    unresolved_after_judge = 0
    for image_path in images:
        output_file = output_dir / f"{image_path.stem}_debug.json"
        os.environ.update(env)
        result = asyncio.run(
            scan_image_path(
                image_path,
                ScanOptions(source_name=image_path.name),
            )
        )
        crops = result.get("crops")
        crop_list = crops if isinstance(crops, list) else []
        image_judge_called = 0
        image_judge_applied = 0
        image_unresolved = 0
        for crop in crop_list:
            if not isinstance(crop, dict):
                continue
            called_count, applied_count, unresolved_count = _crop_judge_counters(crop)
            image_judge_called += called_count
            image_judge_applied += applied_count
            image_unresolved += unresolved_count
        batch_record = {
            "image": str(image_path),
            "number_of_crops": len(crop_list),
            "judge_called_count": image_judge_called,
            "judge_applied_count": image_judge_applied,
            "unresolved_count": image_unresolved,
            "result": result,
        }
        batch_records.append(batch_record)
        total_crops += len(crop_list)
        judge_called += image_judge_called
        judge_applied += image_judge_applied
        unresolved_after_judge += image_unresolved
        with output_file.open("w", encoding="utf-8") as handle:
            json.dump(batch_record, handle, indent=2)

    summary = {
        "images_scanned": len(images),
        "total_crops": total_crops,
        "judge_called": judge_called,
        "judge_applied": judge_applied,
        "unresolved_after_judge": unresolved_after_judge,
    }
    with (output_dir / "batch_summary.json").open("w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)

    print("Batch summary:")
    print(f"images_scanned: {summary['images_scanned']}")
    print(f"total_crops: {summary['total_crops']}")
    print(f"judge_called: {summary['judge_called']}")
    print(f"judge_applied: {summary['judge_applied']}")
    print(f"unresolved_after_judge: {summary['unresolved_after_judge']}")


if __name__ == "__main__":
    main()
