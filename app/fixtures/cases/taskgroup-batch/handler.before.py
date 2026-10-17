from service.batch import run_batch
from service.model import ModelError, ModelWorker


async def answer_all(prompts, audit):
    workers = [ModelWorker(prompt) for prompt in prompts]
    try:
        answers = await run_batch(workers, audit)
    except ModelError as error:
        return {"error": str(error)}
    return {"answers": answers}
