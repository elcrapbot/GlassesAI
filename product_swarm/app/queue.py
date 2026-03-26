from __future__ import annotations

import asyncio

SENTINEL = object()


class WorkQueue:
    def __init__(self, maxsize: int) -> None:
        self._queue: asyncio.Queue[object] = asyncio.Queue(maxsize=maxsize)

    async def put(self, item: object) -> None:
        await self._queue.put(item)

    async def get(self) -> object:
        return await self._queue.get()

    def task_done(self) -> None:
        self._queue.task_done()

    async def close(self, worker_count: int) -> None:
        for _ in range(worker_count):
            await self._queue.put(SENTINEL)
