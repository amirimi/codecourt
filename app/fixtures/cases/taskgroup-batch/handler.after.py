from service.batch import run_batch
from service.model import ModelError, ModelWorker


async def answer_all(prompts, audit):
    workers = [ModelWorker(prompt) for prompt in prompts]
    failed = None
    try:
        answers = await run_batch(workers, audit)
    except* ModelError as group:
        failed = group.exceptions[0]
    if failed is not None:
        return {"error": str(failed)}
    return {"answers": answers}
