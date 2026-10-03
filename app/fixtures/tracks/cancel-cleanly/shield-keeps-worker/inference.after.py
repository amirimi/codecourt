import asyncio


async def run_request(worker, audit):
    task = asyncio.create_task(worker.generate())
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        audit.append("request cancelled")
        raise
