from __future__ import annotations

import asyncio

import numpy as np
from detector import detect_products
from glare import deskew, reduce_glare
from main import health
from runtime import numpy_available, opencv_available


async def run() -> None:
    health_payload = await health()
    print("health:", health_payload)

    if not numpy_available or not opencv_available:
        print("scan_runtime: missing dependencies")
        return

    image = np.zeros((240, 320, 3), dtype=np.uint8)
    processed = deskew(reduce_glare(image))
    crops = detect_products(processed)
    print("processed_shape:", processed.shape)
    print("crop_count:", len(crops))


if __name__ == "__main__":
    asyncio.run(run())
