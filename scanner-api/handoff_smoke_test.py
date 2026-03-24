from __future__ import annotations

import asyncio
import json
from pathlib import Path

from main import ScanHandoffRequest, scan_handoff


async def run() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    sample_image = repo_root / "Test Photos" / "IMG_3810.jpg"
    payload = ScanHandoffRequest(
        image_path=str(sample_image),
        filename=sample_image.name,
        source_host="192.0.2.50",
        source_base_url="http://192.0.2.50",
        media_config_url="http://192.0.2.50/files/media.config",
        media_file_url=f"http://192.0.2.50/files/{sample_image.name}",
        selection_reason="smoke_test",
        day="default",
    )
    result = await scan_handoff(payload)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(run())
