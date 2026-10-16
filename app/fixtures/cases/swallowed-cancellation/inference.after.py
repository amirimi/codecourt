import asyncio
from contextlib import suppress


async def run_request(worker, audit):
    task = asyncio.create_task(worker.generate())
    answer = None
    with suppress(asyncio.CancelledError):
        answer = await task
    if answer is None:
        await audit.write("request cancelled")
        return None
    await audit.write("answered")
    return answer
