import asyncio

from service.inference import run_request


async def run_batch(workers, audit):
    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(run_request(worker, audit)) for worker in workers]
    return [task.result() for task in tasks]
