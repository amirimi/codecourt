"""LiCode probe harness for the authored cancellation example.

It observes one local path. A cooperative asyncio worker is created and exclusively owned by one request.
Nothing here says whether a network adapter forwards cancellation, whether a provider stops inference,
whether billing stops, or whether other scheduling orders behave the same way. Requires Python 3.11+.
"""
import asyncio
import json
import platform
import sys

VERSION_BOUND_SECONDS = 2.0
CLEANUP_BOUND_SECONDS = 0.5


class Worker:
    def __init__(self, audit):
        self.audit = audit
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.task = None
        self.received_cancellation = False

    async def generate(self):
        self.task = asyncio.current_task()
        self.audit.append("worker started")
        self.started.set()
        try:
            await self.release.wait()
            self.audit.append("worker completed")
            return "answer"
        except asyncio.CancelledError:
            self.received_cancellation = True
            self.audit.append("worker cancelled")
            raise


def load_run_request(source):
    namespace = {"__builtins__": {}, "asyncio": asyncio}
    exec(compile(source, "service/inference.py", "exec"), namespace)
    return namespace["run_request"]


def request_state(request):
    if request.cancelled():
        return {"request": "cancelled"}
    error = request.exception()
    if error is not None:
        return {"request": "raised", "error": f"{type(error).__name__}: {error}"}
    value = request.result()
    if isinstance(value, str):
        return {"request": "completed", "value": value}
    return {"request": "completed", "value": repr(value)}


def worker_state(worker):
    task = worker.task
    if task is None:
        return "not started"
    if task.done():
        if task.cancelled():
            return "cancelled"
        if task.exception() is not None:
            return "failed"
        return "completed"
    if task.cancelling():
        return "cancellation pending"
    return "still waiting"


async def observed_request(run_request, worker, audit, moments):
    try:
        return await run_request(worker, audit)
    finally:
        moments["worker_at_request_end"] = worker_state(worker)


async def clean_up(tasks):
    cancelled = 0
    for task in tasks:
        if not task.done():
            task.cancel()
            cancelled += 1
    if tasks:
        await asyncio.wait(tasks, timeout=CLEANUP_BOUND_SECONDS)
    for task in tasks:
        if task.done() and not task.cancelled():
            task.exception()
    return {
        "tasks_cancelled": cancelled,
        "tasks_still_pending": sum(not task.done() for task in tasks),
    }


async def probe(source, check):
    run_request = load_run_request(source)
    audit = []
    worker = Worker(audit)
    moments = {}
    request = asyncio.create_task(observed_request(run_request, worker, audit, moments))
    started = asyncio.create_task(worker.started.wait())
    await asyncio.wait({started, request}, return_when=asyncio.FIRST_COMPLETED)
    if check == "normal":
        worker.release.set()
    elif check == "cancel":
        request.cancel()
    else:
        raise ValueError(f"unknown check {check!r}")
    await asyncio.wait({request})
    started.cancel()
    surviving = asyncio.all_tasks() - {asyncio.current_task(), started}
    observation = {
        **request_state(request),
        "worker_at_request_end": moments.get("worker_at_request_end", "not started"),
        "worker": worker_state(worker),
        "worker_received_cancellation": worker.received_cancellation,
        "tasks_alive_before_cleanup": sum(not task.done() for task in surviving),
        "trace_before_cleanup": list(audit),
    }
    observation["cleanup"] = await clean_up(surviving | {started})
    return observation


async def observe_version(source, check):
    try:
        observation = await asyncio.wait_for(probe(source, check), VERSION_BOUND_SECONDS)
    except TimeoutError:
        return {"status": "incomplete", "reason": f"did not finish within {VERSION_BOUND_SECONDS} s"}
    except Exception as error:
        return {"status": "error", "error": f"{type(error).__name__}: {error}"}
    return {"status": "observed", **observation}


def environment():
    return {
        "implementation": platform.python_implementation(),
        "python": platform.python_version(),
        "platform": sys.platform,
    }


def observe(sources, check):
    return {
        "check": check,
        "environment": environment(),
        "versions": {
            name: asyncio.run(observe_version(source, check)) for name, source in sources.items()
        },
    }


def differences(recorded, fresh, path="versions"):
    if isinstance(recorded, dict) and isinstance(fresh, dict):
        found = []
        for key in sorted(set(recorded) | set(fresh)):
            found.extend(differences(recorded.get(key), fresh.get(key), f"{path}.{key}"))
        return found
    if recorded != fresh:
        return [f"{path}: recorded {recorded!r}, observed {fresh!r}"]
    return []


def main(sources, check, recorded):
    observation = observe(sources, check)
    print(json.dumps(observation, indent=2, sort_keys=True))
    if recorded is None:
        return 0
    changed = differences(recorded["versions"], observation["versions"])
    if changed:
        print("The observation differs from the recorded one:", file=sys.stderr)
        for line in changed:
            print(f"  {line}", file=sys.stderr)
        return 1
    print("Reproduced the recorded observation.", file=sys.stderr)
    return 0
