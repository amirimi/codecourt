"""Families, the universal-gate part: a stub family that rests on an attributed position, with no evidence builder and
no family gate, passes every universal gate and is held to no evidence gate. An interpretation never warrants a central
claim."""

from __future__ import annotations

from curator.domain.contracts import FamilySpec, OptionRole
from curator.domain.outcome import UNIVERSAL_GATES
from curator.services.validate import first_failure
from tests.acceptance import edits
from tests.acceptance.edits import Run
from tests.acceptance.pair import pair

RESPONSE_KINDS = frozenset({"recorded_fact", "observation", "attributed_position"})
STUB_ROLES = {
    "accept": "first_position",
    "accept_narrower": "second_position",
    "keep_existing": "third_position",
    "request": "fourth_position",
}
STUB = FamilySpec(
    key="stub-position",
    title="A stated tradeoff",
    seeds_from=frozenset({"fixed"}),
    central_claim_kinds=frozenset({"attributed_position"}),
    evidence=(),
    cut_rule="stub_cut",
    consequence_rule="stub_cut",
    skeleton="stub_skeleton",
    option_roles=tuple(OptionRole(key=key, response_claims=RESPONSE_KINDS, required=True) for key in STUB_ROLES.values()),
    gates=(),
    outcome_words=(),
)


def stub_run(central_claim: str, family: FamilySpec) -> Run:
    journey = pair().first
    for role, stub_role in STUB_ROLES.items():
        journey = edits.edit_option(journey, role, {"role": stub_role})
    journey = edits.edit_plan(journey, {"family": family.key, "central_claim": central_claim})
    return Run(journey=journey, family=family, catalogue=(), passed=frozenset())


def test_a_stub_family_resting_on_an_attributed_position_passes_every_universal_gate_and_meets_no_evidence_gate(policy, limits):
    found = edits.results(stub_run("cl_report", STUB), policy, limits)
    assert [result.id for result in found] == list(UNIVERSAL_GATES)
    assert not any(result.id.startswith("E") for result in found)
    assert [result for result in found if not result.passed] == []


def test_the_same_plan_with_an_interpretation_as_its_central_claim_fails_w2(policy, limits):
    lenient = STUB.model_copy(update={"central_claim_kinds": frozenset({"attributed_position", "interpretation"})})
    found = edits.results(stub_run("cl_lesson", lenient), policy, limits)
    stopped = first_failure(found)
    assert stopped is not None and stopped.reason == "W2"
