from service.inference import run_request
from service.model import ModelWorker


async def stream(session, audit):
    while session.open:
        prompt = await session.next_prompt()
        answer = await run_request(ModelWorker(prompt), audit)
        if answer is not None:
            await session.send(answer)
