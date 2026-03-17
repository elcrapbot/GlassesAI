from __future__ import annotations

import asyncio
import json
from pathlib import Path

from main import ScanHandoffRequest, scan_handoff


async def run() -> None:
    payload = ScanHandoffRequest(
        image_path=str(Path("/home/daniel/Downloads/IMG_3754.JPG")),
        filename="IMG_3754.JPG",
        source_host="192.168.2.50",
        source_base_url="http://192.168.2.50",
        media_config_url="http://192.168.2.50/files/media.config",
        media_file_url="http://192.168.2.50/files/IMG_3754.JPG",
        selection_reason="smoke_test",
        day="default",
    )
    result = await scan_handoff(payload)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(run())
