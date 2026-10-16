import asyncio


async def run_request(worker, audit):
    task = asyncio.create_task(worker.generate())
    try:
        answer = await task
    except asyncio.CancelledError:
        await audit.write("request cancelled")
        raise
    asyncio.create_task(audit.write("answered"))
    return answer
