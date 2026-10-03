import asyncio

from service.inference import run_request


async def run_batch(workers, audit):
    return await asyncio.gather(*(run_request(worker, audit) for worker in workers))
