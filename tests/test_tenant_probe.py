import subprocess
import sys
from pathlib import Path

import pytest

from app.cases import find_case
from app.evidence import Observed, interpret
from app.probe_runner import DEFAULT_LIMITS, CompletedRun, ProbeRunner, compose_script


CASE = find_case("tenant-profile-cache")
assert CASE is not None
RUNNER = ProbeRunner(sys.executable, DEFAULT_LIMITS)

TENANT_KEYED = """def get_profile(cache, store, tenant_id, user_id):
    key = (tenant_id, user_id)
    if key in cache:
        return cache[key]
    profile = store.load(tenant_id, user_id)
    cache[key] = profile
    return profile
"""

RAISES = """def get_profile(cache, store, tenant_id, user_id):
    return cache[user_id]
"""


def versions(check: str, proposed: str = CASE.proposed_source) -> dict:
    sources = {"proposed": proposed, "comparison": CASE.base_source}
    result = RUNNER.run(compose_script(CASE.harness_source, sources, check, None, CASE.regression_test(check)))
    assert isinstance(result, CompletedRun), result
    return result.document["versions"]


def test_one_tenant_asking_twice_cannot_separate_the_versions():
    observed = versions("repeat")
    for name in ("proposed", "comparison"):
        assert [response["profile_tenant"] for response in observed[name]["responses"]] == ["acme", "acme"]
    assert observed["proposed"]["store_loads"] == ["acme/7"]
    assert observed["comparison"]["store_loads"] == ["acme/7", "acme/7"]
    reading = interpret(CASE, "repeat", Observed(observed))
    assert reading.status == "unresolved"
    assert reading.versions_differ is False
    assert reading.reason == "Only one tenant asks, so this check cannot settle whether tenants are kept apart."


def test_two_tenants_with_one_user_id_see_the_first_tenants_profile_through_the_proposed_cache():
    observed = versions("two_tenants")
    assert [response["profile_tenant"] for response in observed["proposed"]["responses"]] == ["acme", "acme"]
    assert [response["profile_tenant"] for response in observed["comparison"]["responses"]] == ["acme", "globex"]
    reading = interpret(CASE, "two_tenants", Observed(observed))
    assert reading.status == "contradicted"
    assert reading.reason == "Tenant globex received a profile loaded for acme."
    assert reading.requirement == "differs"
    assert reading.versions_differ is True


def test_a_tenant_scoped_key_keeps_the_saving_and_the_isolation():
    observed = versions("two_tenants", TENANT_KEYED)
    assert interpret(CASE, "two_tenants", Observed(observed)).status == "supported"
    assert versions("repeat", TENANT_KEYED)["proposed"]["store_loads"] == ["acme/7"]


def test_a_lookup_that_raises_leaves_the_claim_unresolved():
    reading = interpret(CASE, "two_tenants", Observed(versions("two_tenants", RAISES)))
    assert reading.status == "unresolved"
    assert reading.reason == "The proposed lookup raised KeyError: 7 before tenant isolation could be observed."


def test_rows_and_trace_describe_what_each_version_did():
    observed = versions("two_tenants")
    assert CASE.logic.rows(observed["proposed"]) == [
        ("acme asks for user 7", "Got acme's profile"),
        ("globex asks for user 7", "Got acme's profile"),
        ("Store reads", "1"),
    ]
    assert CASE.logic.trace(observed["comparison"])[-1] == "cache keys afterwards: none"


@pytest.mark.parametrize(("proposed", "passes"), [(CASE.proposed_source, False), (TENANT_KEYED, True)])
def test_the_exported_regression_test_asserts_t1(tmp_path: Path, proposed: str, passes: bool):
    sources = {"proposed": proposed, "comparison": CASE.base_source}
    path = tmp_path / "test_tenant_check.py"
    path.write_text(compose_script(CASE.harness_source, sources, "two_tenants", None, CASE.regression_test("two_tenants")))
    process = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(path)],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=tmp_path,
    )
    assert (process.returncode == 0) is passes, process.stdout
