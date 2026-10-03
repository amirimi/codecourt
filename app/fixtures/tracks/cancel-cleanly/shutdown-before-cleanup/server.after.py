import asyncio


class InferenceServer:
    def __init__(self, pool, audit):
        self.pool = pool
        self.audit = audit
        self.requests: set[asyncio.Task] = set()

    async def close(self) -> None:
        for request in self.requests:
            request.cancel()
        await self.pool.close()
