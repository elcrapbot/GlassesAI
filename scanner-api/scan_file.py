from __future__ import annotations

import argparse
import json
from pathlib import Path

from scan_core import ScanOptions, scan_image_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the scanner pipeline on a local image")
    parser.add_argument("image", type=Path)
    parser.add_argument("--day", default="default")
    parser.add_argument("--dump-crops", type=Path, default=None)
    args = parser.parse_args()

    import asyncio

    result = asyncio.run(
        scan_image_path(
            args.image,
            ScanOptions(day=args.day, dump_dir=args.dump_crops, source_name=args.image.name),
        )
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
