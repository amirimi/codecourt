from __future__ import annotations

import ast
from typing import Literal

from app.cases.model import CaseLogic, Observation, Reading, VersionModel, version_schema
from app.source_policy import SourcePolicy


POLICY = SourcePolicy(
    function="get_profile",
    parameters=("cache", "store", "tenant_id", "user_id"),
    asynchronous=False,
    extra_nodes=(ast.FunctionDef, ast.Subscript, ast.Tuple, ast.In, ast.NotIn),
    attributes=frozenset({"get", "load"}),
    keywords=frozenset(),
)


class Answered(VersionModel):
    asked_by: str
    user: int
    profile_tenant: str


class Refused(VersionModel):
    asked_by: str
    user: int
    raised: str


class ObservedLookups(VersionModel):
    status: Literal["observed"]
    responses: list[Answered | Refused]
    store_loads: list[str]
    cache_keys: list[str]


def responses(version: Observation) -> list[dict[str, object]]:
    entries = version["responses"]
    assert isinstance(entries, list)
    return entries


def response_phrase(response: dict[str, object]) -> str:
    if "raised" in response:
        return f"Raised {response['raised']}"
    return f"Got {response['profile_tenant']}'s profile"


def rows(version: Observation) -> list[tuple[str, str]]:
    loads = version["store_loads"]
    assert isinstance(loads, list)
    return [
        *(
            (f"{response['asked_by']} asks for user {response['user']}", response_phrase(response))
            for response in responses(version)
        ),
        ("Store reads", str(len(loads))),
    ]


def trace(version: Observation) -> list[str]:
    loads = version["store_loads"]
    keys = version["cache_keys"]
    assert isinstance(loads, list) and isinstance(keys, list)
    cached = ", ".join(str(key) for key in keys) or "none"
    return [*(f"store.load {load}" for load in loads), f"cache keys afterwards: {cached}"]


def interpret(check: str, proposed: Observation) -> Reading:
    raised = [response for response in responses(proposed) if "raised" in response]
    if raised:
        return Reading(
            "unresolved",
            f"The proposed lookup raised {raised[0]['raised']} before tenant isolation could be observed.",
            "no_bearing",
        )
    if check == "repeat":
        return Reading(
            "unresolved",
            "Only one tenant asks, so this check cannot settle whether tenants are kept apart.",
            "no_bearing",
        )
    crossed = [response for response in responses(proposed) if response["profile_tenant"] != response["asked_by"]]
    if not crossed:
        return Reading("supported", "Each tenant received its own tenant's profile.", "meets")
    first = crossed[0]
    return Reading(
        "contradicted",
        f"Tenant {first['asked_by']} received a profile loaded for {first['profile_tenant']}.",
        "differs",
    )


def regression_test(check: str, requirement: dict[str, str]) -> str:
    if check == "repeat":
        return '''def test_one_tenant_gets_its_own_profile_each_time():
    """Repeated lookups within one tenant return that tenant's profile."""
    result = observe_version(SOURCES["proposed"], "repeat")
    assert result["status"] == "observed"
    assert all(response.get("profile_tenant") == "acme" for response in result["responses"])
'''
    return f'''def test_each_tenant_receives_only_its_own_profile():
    """{requirement["id"]}: {requirement["text"]}"""
    result = observe_version(SOURCES["proposed"], "two_tenants")
    assert result["status"] == "observed"
    for response in result["responses"]:
        assert response.get("profile_tenant") == response["asked_by"]
'''


LOGIC = CaseLogic(
    policy=POLICY,
    interpret=interpret,
    compared_fields=("responses",),
    rows=rows,
    trace=trace,
    regression_test=regression_test,
    versions=version_schema(ObservedLookups),
)
