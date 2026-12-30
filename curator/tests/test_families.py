"""The registry holds the lineage family, and the contracts admit a family that rests on nothing it rests on."""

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
from curator.domain.families import HELD, LINEAGE, REGISTRY
from curator.domain.policy import enablement
from curator.services.briefs import lesson_lines, review_lesson
from tests.conftest import PACKAGE


STUB = FamilySpec(
    key="stub-position",
    title="A stated tradeoff",
    seeds_from=frozenset({"fixed"}),
    central_claim_kinds=frozenset({"attributed_position"}),
    evidence=(),
    cut_rule="stub_cut",
    consequence_rule="stub_cut",
    skeleton="stub_skeleton",
    option_roles=(
        OptionRole(key="first_position", response_claims=frozenset({"attributed_position"}), required=True),
        OptionRole(key="second_position", response_claims=frozenset({"attributed_position"}), required=True),
        OptionRole(key="third_position", response_claims=frozenset({"recorded_fact"}), required=False),
    ),
    gates=(),
    outcome_words=(),
)
FAMILY_NAME = re.compile(r"[\"']lineage[\"']")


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
        target="codecourt_case",
    )


def test_the_registry_holds_each_family_with_its_builders_cut_rules_and_gates():
    assert REGISTRY.keys() == ("lineage", "held", "revised")
    family = REGISTRY.get("lineage")
    assert family is not None
    assert family.evidence == ("table", "report")
    assert (family.cut_rule, family.consequence_rule) == ("introducing_change", "consequence")
    assert "R1" in family.gates and "E3" in family.gates
    held = REGISTRY.get("held")
    assert held is not None
    assert (held.evidence, held.consequence_rule, held.skeleton) == (("held_table",), None, "merged_then_held")
    assert not {"E4", "E6", "E7", "E8"} & set(held.gates)
    assert [found.key for found in REGISTRY.seeded_by("fixed")] == ["lineage"] == [found.key for found in REGISTRY.seeded_by("reverted")]
    assert [found.key for found in REGISTRY.seeded_by("held")] == ["held"]
    assert "bug" in family.outcome_words
    revised = REGISTRY.get("revised")
    assert revised is not None
    assert (revised.evidence, revised.cut_rule, revised.consequence_rule) == (("review",), "reviewed_commit", "revision")
    assert [role.key for role in revised.option_roles if role.required] == ["accept", "keep_existing", "request"]
    assert {"V1", "V2"} <= set(revised.gates) and not {"V1", "V2"} & {*family.gates, *held.gates}
    assert [found.key for found in REGISTRY.seeded_by("revised")] == ["revised"]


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
    assert enablement(policy, "lineage") is None
    stopped = enablement(policy, "stub-position")
    assert stopped is not None and stopped.reason == "family_not_enabled"


def test_no_stage_names_a_family():
    """The registry names the family, and the command line has a command of the same name. No stage names it."""
    package = PACKAGE
    for path in sorted(package.rglob("*.py")):
        if path.name in ("families.py", "cli.py"):
            continue
        assert FAMILY_NAME.search(path.read_text()) is None, f"{path.relative_to(package)} names a family"


def test_only_a_family_with_its_own_lesson_tells_the_reveal_and_its_review_what_the_payoff_draws_from():
    assert lesson_lines(LINEAGE) == [] == review_lesson(LINEAGE)
    assert HELD.lesson is not None
    assert lesson_lines(HELD) == ["Payoff:", HELD.lesson]
    assert review_lesson(HELD) == [f"## What the payoff draws from\n\n{HELD.lesson}"]
