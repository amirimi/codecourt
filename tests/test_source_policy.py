import pytest

from app.cancellation_case import load_case
from app.source_policy import SourceRejected, validate_run_request


CASE = load_case()


@pytest.mark.parametrize("source", [CASE.proposed_source, CASE.base_source])
def test_the_authored_versions_are_admissible(source: str):
    validate_run_request(source)


def test_cancelling_and_gathering_the_owned_task_is_admissible():
    validate_run_request(
        """async def run_request(worker, audit):
    task = asyncio.create_task(worker.generate())
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        raise
"""
    )


def test_an_unknown_local_name_is_admissible_and_fails_when_run():
    validate_run_request(
        """async def run_request(worker, audit):
    return await asyncio.shield(tsk)
"""
    )


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("import os\n", "Define exactly one function: async def run_request(worker, audit)."),
        ("async def run_request(worker):\n    pass\n", "run_request must take exactly (worker, audit)."),
        ("async def run_request(worker, audit)\n    pass\n", "Line 1 does not parse: expected ':'"),
        (
            "async def run_request(worker, audit):\n    import os\n",
            "Line 2 uses Import, which this check does not run.",
        ),
        (
            "async def run_request(worker, audit):\n    while True:\n        pass\n",
            "Line 2 uses While, which this check does not run.",
        ),
        (
            "async def run_request(worker, audit):\n    return worker.__class__\n",
            "Line 2 reads worker.__class__, which this check does not allow.",
        ),
        (
            "async def run_request(worker, audit):\n    return asyncio.shield.__globals__\n",
            "Line 2 uses a chained attribute, which this check does not allow.",
        ),
        (
            "async def run_request(worker, audit):\n    return __builtins__\n",
            "Line 2 names __builtins__, which this check does not allow.",
        ),
        (
            "async def run_request(worker, audit):\n    return [x for x in audit]\n",
            "Line 2 uses ListComp, which this check does not run.",
        ),
        ("async def run_request(worker, audit):\n" + "    pass\n" * 40, "Keep the edit within 40 lines."),
    ],
)
def test_constructs_outside_the_allow_list_are_rejected_with_a_line(source: str, message: str):
    with pytest.raises(SourceRejected) as rejected:
        validate_run_request(source)
    assert str(rejected.value) == message
