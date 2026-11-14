"""Adapter: the `licode_case` capacity and slot limits of section 9, rendering the hand-built pair to two case folders,
and the plans it cannot show coming back unrendered with their reason."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest
import yaml

from curator.adapters.licode_case import CAPACITY, LIMITS, LicodeCase
from curator.domain.contracts import CaseDraft, Decision, Option, Unrendered
from curator.domain.families import F1
from curator.domain.gates import GATES, GateContext
from tests.acceptance import edits
from tests.acceptance.edits import Run
from tests.acceptance.pair import Journey, blob_id, pair
from tests.conftest import CURATOR
from tests.golden.blobs import COMPAT, HEAD_4851, REPOSITORY_ROOT

PAIR = pair()
FIELD_WORD = re.compile(r"[\"'](carry|echo|unwind)[\"']|\b(carry|echo|unwind)\s*[:=]|\.(carry|echo|unwind)\b")
ALLOWED = {Path("adapters") / "licode_case.py", Path("services") / "write.py"}


@pytest.fixture(scope="module")
def case(requests_profile) -> LicodeCase:
    return LicodeCase(profile=requests_profile, repository_root=REPOSITORY_ROOT, python=Path("python"))


def drafted(case: LicodeCase, journey: Journey) -> CaseDraft:
    draft = case.render(journey.composition.plan, journey.evidence)
    assert isinstance(draft, CaseDraft), draft
    return draft


def files_of(draft: CaseDraft) -> dict[str, str]:
    return {each.path: each.text for each in draft.files}


def test_capacity_and_limits_are_those_section_9_declares(case):
    assert case.capacity() == CAPACITY
    assert (CAPACITY.decisions, CAPACITY.options_per_decision, CAPACITY.files, CAPACITY.views) == ((1,), (4,), 2, 3)
    assert (CAPACITY.changed_lines, CAPACITY.excerpt_lines, CAPACITY.view_lines) == (60, 120, 80)
    assert CAPACITY.events == {"merged", "released", "disclosed", "reverted", "reported"}
    characters = {slot: limit.characters for slot, limit in case.limits().slots.items()}
    assert characters == {
        "situation": 120, "label": 40, "detail": 90, "response": 200, "tab": 32,
        "title": 60, "text": 320, "aside": 240, "quote": 320, "payoff": 200,
    }
    assert {limit.sentences for limit in LIMITS.slots.values()} == {2}


def test_the_pair_renders_to_two_case_folders(case):
    first, second = drafted(case, PAIR.first), drafted(case, PAIR.second)
    assert first.key == "requests-4718-strip-authorization-header-whenever-root-url-changes"
    assert second.key == "requests-4851-proper-handling-for-default-ports-in-auth-stripping"
    assert set(files_of(first)) == {
        "case.yaml", "sessions.before.py", "sessions.after.py", "sources/HISTORY-v2.20.0.md", "sources/HISTORY-v2.20.1.md",
        "sources/issue-4850.md", "evidence/check.py", "evidence/probes.json", "evidence/compat.after.py",
    }
    assert {"caller.py", "utils.before.py", "utils.after.py", "sources/pull-4851.md", "evidence/compat.before.py"} <= set(files_of(second))
    assert files_of(first)["evidence/check.py"] == files_of(second)["evidence/check.py"]


def test_directions_unwind_and_record_come_from_the_plan_through_the_role_table(case):
    document = yaml.safe_load(files_of(drafted(case, PAIR.first))["case.yaml"])
    assert [direction["key"] for direction in document["directions"]] == ["carry", "narrow", "keep", "hold"]
    assert document["directions"][0]["label"] == "Merge `should_strip_auth`"
    assert [(event["date"], event["kind"]) for event in document["unwind"]] == [
        ("2018-10-18", "released"), ("2018-10-29", "broke"), ("2018-11-08", "released"),
    ]
    assert document["record"]["outcome"] == "merged_then_fixed"
    assert document["provenance"]["source_url"] == "https://github.com/psf/requests/pull/4718"
    second = yaml.safe_load(files_of(drafted(case, PAIR.second))["case.yaml"])
    assert second["record"]["base"] == "857e9b7ac20c3accf4cc328f594aecb8b6a644a6"
    assert second["views"] == [{"key": "caller", "label": "Caller", "path": "requests/sessions.py", "file": "caller.py"}]


def test_probes_json_records_each_side_s_files_and_values(case):
    document = json.loads(files_of(drafted(case, PAIR.second))["evidence/probes.json"])
    assert [probe["id"] for probe in document["probes"]] == ["d1", "d2", "d3", "d4", "c1", "c2"]
    after = document["sides"]["after"]
    assert after["files"] == {"requests/sessions.py": "sessions.after.py", "requests/utils.py": "utils.after.py", "requests/compat.py": "evidence/compat.after.py"}
    assert after["results"]["d1"] == {"outcome": "value", "value": False, "exception": None}
    assert document["sides"]["before"]["results"]["d1"]["value"] is True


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
    extra = Option(role="defer", label="Ask again", detail="Ask once more.", cites=(), grounding="counterfactual", response=())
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
def test_a_plan_the_format_cannot_show_comes_back_unrendered_with_its_reason(case, journey, reason, policy):
    built = journey()
    rendered = case.render(built.composition.plan, built.evidence)
    assert isinstance(rendered, Unrendered)
    assert rendered.reason == reason
    context = GateContext(composition=built.composition, evidence=built.evidence, family=F1, policy=policy, capacity=CAPACITY, limits=LIMITS, catalogue=(), passed_cuts=frozenset())
    assert not GATES["L0"](context).passed


def test_l0_holds_for_the_pair(policy):
    context = GateContext(composition=PAIR.first.composition, evidence=PAIR.first.evidence, family=F1, policy=policy, capacity=CAPACITY, limits=LIMITS, catalogue=(), passed_cuts=frozenset())
    assert GATES["L0"](context).passed


def test_a_plan_with_no_decision_and_one_with_two_still_validate_their_universal_gates(policy):
    for built in (no_decision(), two_decisions()):
        found = edits.results(Run(journey=built, family=F1, catalogue=(), passed=frozenset()), policy)
        assert [result.id for result in found if not result.passed] == []


def test_a_slot_over_its_limit_fails_p1_before_rendering(policy):
    built = edits.edit_option(PAIR.first, "keep_existing", {"detail": "Strip `Authorization` only when the hostname changes, and keep it for every other redirect."})
    found = edits.results(Run(journey=built, family=F1, catalogue=(), passed=frozenset()), policy)
    assert not edits.gate(found, "P1").passed


def test_no_module_outside_the_adapter_and_write_names_a_case_field():
    package = CURATOR / "curator"
    for path in sorted(package.rglob("*.py")):
        if path.relative_to(package) in ALLOWED:
            continue
        assert FIELD_WORD.search(path.read_text()) is None, f"{path.relative_to(package)} names a case.yaml field"



def test_a_followed_module_is_cut_to_whole_statements_around_the_lines_the_harness_used(case):
    journey = PAIR.second
    blob = journey.evidence.texts[edits.version(journey, blob_id(COMPAT, HEAD_4851)).object_sha256]
    line = next(number for number, text in enumerate(blob.splitlines(), start=1) if text.strip().startswith("from urllib.parse import urlparse"))
    for probe in ("d1", "d2", "d3", "d4", "c1", "c2"):
        found = edits.observation(journey, f"obs_{probe}_{HEAD_4851[:8]}")
        journey = edits.edit_observation(journey, found.id, {"used": {**found.used, COMPAT: ((line, line),)}})
    followed = files_of(drafted(case, journey))["evidence/compat.after.py"]
    assert ast.parse(followed) is not None
    assert followed.startswith("if is_py2:")
    assert "from urllib.parse import urlparse" in followed
