"""Adapter: the `codecourt_case` capacity and slot limits of section 9, rendering the hand-built pair to two case folders,
and the plans it cannot show coming back unrendered with their reason."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from curator.adapters.codecourt_case import CAPACITY, CodeCourtCase
from curator.domain.contracts import CaseDraft, Decision, Option, Unrendered
from curator.domain.families import LINEAGE
from curator.domain.gates.context import GateContext
from curator.domain.gates.registry import GATES
from tests.acceptance import edits
from tests.acceptance.edits import Run
from tests.acceptance.pair import Journey, pair, reviewed
from tests.conftest import PACKAGE

PAIR = pair()
FIELD_WORD = re.compile(r"[\"'](carry|echo|unwind)[\"']|\b(carry|echo|unwind)\s*[:=]|\.(carry|echo|unwind)\b")
ALLOWED = {Path("adapters") / "codecourt_case.py", Path("services") / "write.py"}


@pytest.fixture(scope="module")
def case(requests_profile, codecourt) -> CodeCourtCase:
    return CodeCourtCase(profile=requests_profile, checkout=codecourt, python=Path("python"))


def drafted(case: CodeCourtCase, journey: Journey) -> CaseDraft:
    draft = case.render(journey.composition.plan, journey.evidence)
    assert isinstance(draft, CaseDraft), draft
    return draft


def files_of(draft: CaseDraft) -> dict[str, str]:
    return {each.path: each.text for each in draft.files}


def test_capacity_and_limits_are_those_section_9_declares(case):
    assert case.capacity() == CAPACITY
    assert (CAPACITY.decisions, CAPACITY.options_per_decision, CAPACITY.files, CAPACITY.views) == ((1,), (2, 3, 4), 2, 3)
    assert CAPACITY.required_roles == ("accept", "keep_existing")
    assert (CAPACITY.changed_lines, CAPACITY.excerpt_lines, CAPACITY.view_lines) == (60, 240, 80)
    assert CAPACITY.events == {"reviewed", "merged", "released", "disclosed", "reverted", "reported"}
    characters = {slot: limit.characters for slot, limit in case.limits().slots.items()}
    assert characters == {
        "situation": 120, "context": 400, "label": 40, "detail": 90, "response": 200, "tab": 32,
        "title": 60, "text": 320, "aside": 240, "quote": 320, "payoff": 200,
    }
    assert {limit.sentences for limit in case.limits().slots.values()} == {2, 3}


def test_the_journey_renders_to_one_case_folder(case):
    first = drafted(case, PAIR.first)
    assert first.key == "requests-4718-strip-authorization-header-whenever-root-url-changes"
    assert set(files_of(first)) == {
        "case.yaml", "sessions.before.py", "sessions.after.py", "sources/HISTORY-v2.20.0.md", "sources/HISTORY-v2.20.1.md",
        "sources/issue-4850.md", "evidence/check.py", "evidence/probes.json", "evidence/compat.after.py",
    }


def test_directions_unwind_and_record_come_from_the_plan_through_the_role_table(case):
    document = yaml.safe_load(files_of(drafted(case, PAIR.first))["case.yaml"])
    assert [direction["key"] for direction in document["directions"]] == ["carry", "narrow", "keep", "hold"]
    assert document["directions"][0]["label"] == "Merge `should_strip_auth`"
    assert [(event["date"], event["kind"]) for event in document["unwind"]] == [
        ("2018-10-18", "released"), ("2018-10-29", "broke"), ("2018-11-08", "released"),
    ]
    assert document["record"]["outcome"] == "merged_then_fixed"
    assert document["provenance"]["source_url"] == "https://github.com/psf/requests/pull/4718"


def test_a_change_revised_in_its_review_records_that_the_project_asked_for_a_change_and_tells_the_comment_later(case):
    journey = reviewed(PAIR.first)
    outcomes = tuple(found.model_copy(update={"outcome": "revised_before_merge"}) if found.cut == "cut_4718" else found for found in journey.evidence.episode.outcomes)
    journey = edits.with_episode(journey, journey.evidence.episode.model_copy(update={"outcomes": outcomes}))
    document = yaml.safe_load(files_of(drafted(case, journey))["case.yaml"])
    record = document["record"]
    assert (record["outcome"], document["taken"]) == ("revised_before_merge", "hold")
    remark = "A reviewer comments on pull request 4718."
    assert remark not in [note["summary"] for note in record["review_notes"]]
    assert record["later"][0]["summary"] == remark


def no_decision() -> Journey:
    plan = edits.plan_of(PAIR.first)
    return edits.edit_plan(PAIR.first, {"decisions": (), "beats": tuple(beat for beat in plan.beats if beat.phase != "decide")})


def two_decisions() -> Journey:
    plan = edits.plan_of(PAIR.first)
    decision = plan.decisions[0]
    again = edits.beat(PAIR.first, "b_decide").model_copy(update={"id": "b_decide_again", "decision": "dec_again"})
    beats = (*plan.beats[:2], again, *plan.beats[2:])
    return edits.edit_plan(PAIR.first, {"decisions": (decision, decision.model_copy(update={"id": "dec_again"})), "beats": beats})


def five_options() -> Journey:
    decision = edits.plan_of(PAIR.first).decisions[0]
    extra = Option(role="request", label="Ask again", detail="Ask once more.", cites=(), grounding="counterfactual", response=())
    return edits.edit_decision(PAIR.first, Decision(id=decision.id, cut=decision.cut, question=None, options=(*decision.options, extra)))


def objected_event() -> Journey:
    episode = PAIR.first.evidence.episode
    changed = []
    for event in episode.events:
        if event.id == "Er2200":
            changed.append(event.model_copy(update={"kind": "objected"}))
        else:
            changed.append(event)
    return edits.with_episode(PAIR.first, episode.model_copy(update={"events": tuple(changed)}))


@pytest.mark.parametrize(
    ("journey", "reason"),
    [(no_decision, "no_decision"), (two_decisions, "several_decisions"), (five_options, "options_do_not_map"), (objected_event, "event_kind_unsupported")],
)
def test_a_plan_the_format_cannot_show_comes_back_unrendered_with_its_reason(case, journey, reason, policy, limits):
    built = journey()
    rendered = case.render(built.composition.plan, built.evidence)
    assert isinstance(rendered, Unrendered)
    assert rendered.reason == reason
    context = GateContext(composition=built.composition, evidence=built.evidence, family=LINEAGE, policy=policy, capacity=CAPACITY, limits=limits, catalogue=(), passed_cuts=frozenset())
    assert not GATES["L0"](context).passed


def test_l0_holds_for_the_pair(policy, limits):
    context = GateContext(composition=PAIR.first.composition, evidence=PAIR.first.evidence, family=LINEAGE, policy=policy, capacity=CAPACITY, limits=limits, catalogue=(), passed_cuts=frozenset())
    assert GATES["L0"](context).passed


def test_a_plan_with_no_decision_and_one_with_two_still_validate_their_universal_gates(policy, limits):
    for built in (no_decision(), two_decisions()):
        found = edits.results(Run(journey=built, family=LINEAGE, catalogue=(), passed=frozenset()), policy, limits)
        assert [result.id for result in found if not result.passed] == []


def test_a_slot_over_its_limit_fails_p1_before_rendering(policy, limits):
    built = edits.edit_option(PAIR.first, "keep_existing", {"detail": "Strip `Authorization` only when the hostname changes, and keep it for every other redirect."})
    found = edits.results(Run(journey=built, family=LINEAGE, catalogue=(), passed=frozenset()), policy, limits)
    assert not edits.gate(found, "P1").passed


def test_no_module_outside_the_adapter_and_write_names_a_case_field():
    package = PACKAGE
    for path in sorted(package.rglob("*.py")):
        if path.relative_to(package) in ALLOWED:
            continue
        assert FIELD_WORD.search(path.read_text()) is None, f"{path.relative_to(package)} names a case.yaml field"



