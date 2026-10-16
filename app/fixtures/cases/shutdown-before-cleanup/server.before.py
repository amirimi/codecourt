import asyncio


class InferenceServer:
    def __init__(self, pool, audit):
        self.pool = pool
        self.audit = audit
        self.requests: set[asyncio.Task] = set()

    async def close(self) -> None:
        for request in self.requests:
            request.cancel()
        await asyncio.gather(*self.requests, return_exceptions=True)
        await self.pool.close()
