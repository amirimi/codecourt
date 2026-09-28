import pytest

from app.cases import find_case
from app.source_policy import SourceRejected


CASE = find_case("inference-request-cancellation")
TENANT = find_case("tenant-profile-cache")
assert CASE is not None and TENANT is not None


@pytest.mark.parametrize("source", [CASE.proposed_source, CASE.base_source])
def test_the_authored_versions_are_admissible(source: str):
    CASE.logic.policy.validate(source)


def test_cancelling_and_gathering_the_owned_task_is_admissible():
    CASE.logic.policy.validate(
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
    CASE.logic.policy.validate(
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
        CASE.logic.policy.validate(source)
    assert str(rejected.value) == message


@pytest.mark.parametrize("source", [TENANT.proposed_source, TENANT.base_source])
def test_the_tenant_versions_are_admissible(source: str):
    TENANT.logic.policy.validate(source)


def test_a_tenant_scoped_key_is_admissible():
    TENANT.logic.policy.validate(
        """def get_profile(cache, store, tenant_id, user_id):
    key = (tenant_id, user_id)
    if key in cache:
        return cache[key]
    profile = store.load(tenant_id, user_id)
    cache[key] = profile
    return profile
"""
    )


@pytest.mark.parametrize(
    ("source", "message"),
    [
        (CASE.proposed_source, "Define exactly one function: def get_profile(cache, store, tenant_id, user_id)."),
        (
            "def get_profile(cache, store, tenant_id, user_id):\n    return store.loads\n",
            "Line 2 reads store.loads, which this check does not allow.",
        ),
        (
            "def get_profile(cache, store, tenant_id, user_id):\n    return [key for key in cache]\n",
            "Line 2 uses ListComp, which this check does not run.",
        ),
    ],
)
def test_each_case_admits_only_its_own_function(source: str, message: str):
    with pytest.raises(SourceRejected) as rejected:
        TENANT.logic.policy.validate(source)
    assert str(rejected.value) == message
