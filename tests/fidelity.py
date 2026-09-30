"""The native side of the fidelity suite: every authored snapshot and test edit, and edits that stress asyncio.

`python -m tests.fidelity` rewrites `frontend/e2e/fidelity.json` from native CPython. Pytest checks the file is
current, and Playwright runs every entry through the product in Pyodide and compares the recorded outcome.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.cases import find_case
from app.cases.model import AuthoredCase
from app.check_script import compose_script
from tests.support import native


FIXTURE_PATH = Path(__file__).parent.parent / "frontend" / "e2e" / "fidelity.json"
REQUEST = "async def run_request(worker, audit):\n"
SHIELD_THEN = (
    "    task = asyncio.create_task(worker.generate())\n"
    "    try:\n"
    "        return await asyncio.shield(task)\n"
    "    except asyncio.CancelledError:\n"
)

CANCELLATION_EDITS = {
    "tsk typo": REQUEST
    + "    task = asyncio.create_task(worker.generate())\n    try:\n        return await asyncio.shield(tsk)\n"
    + '    except asyncio.CancelledError:\n        audit.append("request cancelled")\n        raise\n',
    "cancel without await": REQUEST + SHIELD_THEN + '        task.cancel()\n        audit.append("request cancelled")\n        raise\n',
    "cancel and await": REQUEST
    + SHIELD_THEN
    + '        task.cancel()\n        await asyncio.gather(task, return_exceptions=True)\n'
    + '        audit.append("request cancelled")\n        raise\n',
    "swallows cancellation": REQUEST + SHIELD_THEN + "        await asyncio.sleep(30)\n",
    "extra fire-and-forget task": REQUEST
    + "    task = asyncio.create_task(worker.generate())\n    asyncio.create_task(asyncio.sleep(1))\n"
    + "    try:\n        return await asyncio.shield(task)\n"
    + '    except asyncio.CancelledError:\n        audit.append("request cancelled")\n        raise\n',
    "wait_for with timeout": REQUEST
    + "    task = asyncio.create_task(worker.generate())\n    try:\n        return await asyncio.wait_for(task, timeout=5)\n"
    + '    except asyncio.CancelledError:\n        audit.append("request cancelled")\n        raise\n',
    "gather the coroutine": REQUEST
    + "    try:\n        return await asyncio.gather(worker.generate())\n"
    + '    except asyncio.CancelledError:\n        audit.append("request cancelled")\n        raise\n',
    "cancel then yield once": REQUEST
    + SHIELD_THEN
    + '        task.cancel()\n        await asyncio.sleep(0)\n        audit.append("request cancelled")\n        raise\n',
    "return before the worker starts": REQUEST + '    task = asyncio.create_task(worker.generate())\n    return "early"\n',
    "unbounded recursion": REQUEST + "    return await run_request(worker, audit)\n",
    "refuses cancellation twice": REQUEST
    + SHIELD_THEN
    + "        try:\n            await asyncio.sleep(30)\n        except asyncio.CancelledError:\n"
    + "            await asyncio.sleep(30)\n",
    "cancelling count after cancel": REQUEST
    + SHIELD_THEN
    + "        task.cancel()\n        task.cancel()\n        audit.append(task.cancelling())\n        raise\n",
}

TENANT_EDITS = {
    "tenant-keyed fix": "def get_profile(cache, store, tenant_id, user_id):\n    key = (tenant_id, user_id)\n"
    "    if key in cache:\n        return cache[key]\n    profile = store.load(tenant_id, user_id)\n"
    "    cache[key] = profile\n    return profile\n",
    "raises KeyError": "def get_profile(cache, store, tenant_id, user_id):\n    return cache[user_id]\n",
}


def variants(case: AuthoredCase, edits: dict[str, str]) -> dict[str, str]:
    return {"proposed as authored": case.proposed_source, "base as the proposed code": case.base_source, **edits}


def native_outcome(case: AuthoredCase, check: str, source: str) -> dict[str, object]:
    sources = {"proposed": source, "comparison": case.base_source}
    result = native.execute(compose_script(case.harness_source, sources, check, None, case.regression_test(check)))
    match result:
        case {"kind": "timed_out"}:
            return {"kind": "timeout"}
        case {"kind": "exited", "exit_status": 0, "stdout": str() as stdout}:
            return {"kind": "completed", "versions": json.loads(stdout)["versions"]}
        case _:
            raise AssertionError(f"A fidelity entry must complete or time out natively: {result!r}")


def entries() -> list[dict[str, object]]:
    cancellation = find_case("inference-request-cancellation")
    tenant = find_case("tenant-profile-cache")
    assert cancellation is not None and tenant is not None
    found = []
    for case, edits in ((cancellation, CANCELLATION_EDITS), (tenant, TENANT_EDITS)):
        for variant, source in variants(case, edits).items():
            case.logic.policy.validate(source)
            for check in case.checks:
                found.append(
                    {
                        "case": case.key,
                        "variant": variant,
                        "check": check.key,
                        "source": source,
                        "native": native_outcome(case, check.key, source),
                    }
                )
    return found


def main() -> None:
    FIXTURE_PATH.write_text(json.dumps(entries(), indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
