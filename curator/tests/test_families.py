"""The registry holds F1 and F2, and the contracts admit a family that rests on nothing F1 and F2 rest on."""

import re
from datetime import UTC, date, datetime

from curator.domain.contracts import (
    Beat,
    Decision,
    Episode,
    EvidenceRef,
    Exhibit,
    FamilySpec,
    JourneyPlan,
    Option,
    OptionRole,
    Sentence,
)
from curator.domain.families import REGISTRY
from curator.domain.policy import enablement
from tests.conftest import CURATOR


STUB = FamilySpec(
    key="stub-position",
    title="A stated tradeoff",
    central_claim_kinds=frozenset({"attributed_position"}),
    evidence=(),
    cut_rule="stub_cut",
    skeleton="stub_skeleton",
    option_roles=(
        OptionRole(key="first_position", response_claims=frozenset({"attributed_position"})),
        OptionRole(key="second_position", response_claims=frozenset({"attributed_position"})),
        OptionRole(key="third_position", response_claims=frozenset({"recorded_fact"})),
    ),
    requires=None,
    gates=(),
    outcome_words=(),
    failure_shown=False,
    fallback=None,
    fallback_reasons=(),
)
FAMILY_NAME = re.compile(r"[\"'](F1|F2|F3)[\"']")


def option(role: str) -> Option:
    return Option(role=role, label=role, detail="A position a participant held.", cites=(), grounding="participant", response=())


def stub_plan(decisions: tuple[Decision, ...]) -> JourneyPlan:
    quote = EvidenceRef(version_id="av_1", start=0, end=10, sha256="0" * 64)
    beats = [Beat(id="b0", phase="entry", exhibits=("x1",), prose={"situation": (Sentence(template="Two positions.", rendered="Two positions.", claims=()),)}, event=None, cites=(), decision=None)]
    beats += [Beat(id=f"d{index}", phase="decide", exhibits=(), prose={}, event=None, cites=(), decision=decision.id) for index, decision in enumerate(decisions)]
    return JourneyPlan(
        id="plan_stub",
        family=STUB.key,
        episode="ep_stub",
        cuts=("cut_stub",),
        exhibits=(Exhibit(id="x1", kind="quote", ref=quote.sha256, disclose="entry", available_by=datetime(2020, 1, 1, tzinfo=UTC)),),
        quotes=(quote,),
        beats=tuple(beats),
        decisions=decisions,
        central_claim="claim_position",
        payoff=(),
        target="licode_case",
    )


def test_the_registry_holds_f1_and_f2_built_as_a_pair_and_f3_as_f2s_fallback():
    assert REGISTRY.keys() == ("F1", "F2", "F3")
    second, repair = REGISTRY.get("F2"), REGISTRY.get("F3")
    assert second is not None and second.requires == "F1"
    assert [family.key for family in REGISTRY.dependents("F1")] == ["F2"]
    assert second.fallback == "F3" and second.fallback_reasons == ("E9", "review_refused_twice")
    assert repair is not None and repair.requires is None and "attribution" not in repair.evidence
    assert REGISTRY.fallbacks() == frozenset({"F3"})


def test_f2_and_f3_refuse_outcome_words_and_f1_refuses_failure_words():
    first, second, repair = REGISTRY.get("F1"), REGISTRY.get("F2"), REGISTRY.get("F3")
    assert first is not None and second is not None and repair is not None
    assert "bug" in first.outcome_words and not first.failure_shown
    assert second.outcome_words == repair.outcome_words and "merged" in repair.outcome_words and "bug" not in repair.outcome_words
    assert second.failure_shown and repair.failure_shown


def test_a_stub_family_resting_on_an_attributed_position_registers_without_touching_any_stage():
    registry = REGISTRY.with_family(STUB)
    family = registry.get("stub-position")
    assert family is not None
    assert family.evidence == () and family.gates == ()
    assert REGISTRY.get("stub-position") is None


def test_a_plan_with_no_decision_and_one_with_two_of_three_options_are_valid_records():
    assert stub_plan(()).decisions == ()
    first = Decision(id="dec1", cut="cut_stub", question=None, options=tuple(option(role.key) for role in STUB.option_roles))
    second = Decision(id="dec2", cut="cut_stub", question=None, options=(option("first_position"), option("third_position")))
    assert len(stub_plan((first, second)).decisions) == 2


def test_an_episode_without_probes_or_attribution_is_a_valid_record():
    episode = Episode(id="ep_stub", profile="psf-requests", seed="seed", versions=(), relationships=(), events=(), probes=(), observations=(), discriminating=(), attribution=None, cuts=(), outcomes=(), horizon=date(2026, 11, 13))
    assert episode.attribution is None


def test_a_family_that_policy_does_not_enable_gives_family_not_enabled(policy):
    assert enablement(policy, "F1") is None
    stopped = enablement(policy, "stub-position")
    assert stopped is not None and stopped.reason == "family_not_enabled"


def test_no_stage_names_a_family():
    package = CURATOR / "curator"
    for path in sorted(package.rglob("*.py")):
        if path.name == "families.py":
            continue
        assert FAMILY_NAME.search(path.read_text()) is None, f"{path.relative_to(package)} names a family"
