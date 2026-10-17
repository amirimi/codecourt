import asyncio

from service.inference import run_request
from service.model import ModelWorker


async def generate(prompt: str, deadline_seconds: float) -> str:
    audit: list[str] = []
    worker = ModelWorker(prompt)
    async with asyncio.timeout(deadline_seconds):
        return await run_request(worker, audit)
