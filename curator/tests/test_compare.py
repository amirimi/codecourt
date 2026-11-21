"""The comparator on hand-built journey records: what decides the verdict, what is only reported, each difference's
kind, the builds it compares, and two evals set side by side."""

from datetime import UTC, datetime

from curator.domain.compare import BuildRecord, BuildState, compare, manifest_build, side_by_side
from curator.domain.runs import (
    BeatRecord,
    CitationRecord,
    DecisionRecord,
    GateRecord,
    JourneyRecord,
    OptionRecord,
    RunManifest,
    SlotRecord,
)

CUT = "cut_4718"
ACCEPT = OptionRecord(role="accept", hunks=())
KEEP = OptionRecord(role="keep_existing", hunks=())
NARROWER = OptionRecord(role="accept_narrower", hunks=(1, 2))
CITED = CitationRecord(version="av_sessions", start=10, end=14)
RESPONSE = SlotRecord(name="option:accept.response", text="The change stripped the header on a port change.", sentences=1, claims=("claim_a", "claim_b"), citations=())
BEAT_CITES = SlotRecord(name=f"{CUT}:merged.cites", text="", sentences=0, claims=(), citations=(CITED,))
SITUATION = SlotRecord(name=f"{CUT}:entry.situation", text="It kept the header on a redirect.", sentences=1, claims=(), citations=())
MOMENT = datetime(2026, 11, 19, tzinfo=UTC)


def journey(**update: object) -> JourneyRecord:
    base = JourneyRecord(
        seed="seed_psf-requests_857e9b7ac20c",
        family="lineage",
        outcome="written",
        reason="every gate passed",
        stopped=None,
        stage=None,
        flags=("answer_given_away",),
        decisions=(DecisionRecord(cut=CUT, options=(ACCEPT, KEEP, NARROWER)),),
        beats=(BeatRecord(id=f"{CUT}:entry", phase="entry", event=None), BeatRecord(id=f"{CUT}:merged", phase="reveal", event="ev_merged")),
        slots=(SITUATION, RESPONSE, BEAT_CITES),
        gates=(GateRecord(id="P1", passed=True), GateRecord(id="T5", passed=True)),
        templated=(),
        review=(),
    )
    return base.model_copy(update=update)


def with_options(*options: OptionRecord) -> JourneyRecord:
    return journey(decisions=(DecisionRecord(cut=CUT, options=options),))


def with_slot(slot: SlotRecord) -> JourneyRecord:
    return journey(slots=tuple(slot if each.name == slot.name else each for each in journey().slots))


def build(number: int, record: JourneyRecord, state: BuildState = "complete") -> BuildRecord:
    return BuildRecord(build=number, state=state, detail="", journeys=(record,))


def against_baseline(found: JourneyRecord):
    return compare((build(1, journey()), build(2, found)))


def kinds(comparison) -> list[tuple[str, str, bool]]:
    return [(difference.field, difference.kind, difference.decides) for difference in comparison.differences]


def test_identical_builds_agree_with_no_difference():
    found = compare((build(1, journey()), build(2, journey()), build(3, journey())))
    assert (found.verdict, found.baseline, found.compared, found.differences) == ("agree", 1, (1, 2, 3), ())


def test_an_added_option_disagrees():
    found = against_baseline(with_options(ACCEPT, KEEP, NARROWER, OptionRecord(role="request", hunks=())))
    assert found.verdict == "disagree"
    assert kinds(found) == [(f"decision {CUT} options", "added", True)]
    assert found.differences[0].found == "request" and found.differences[0].build == 2


def test_a_removed_option_disagrees():
    found = against_baseline(with_options(ACCEPT, KEEP))
    assert (found.verdict, kinds(found)) == ("disagree", [(f"decision {CUT} options", "removed", True)])
    assert found.differences[0].baseline == "accept_narrower"


def test_a_changed_kept_hunk_disagrees():
    found = against_baseline(with_options(ACCEPT, KEEP, OptionRecord(role="accept_narrower", hunks=(1,))))
    assert (found.verdict, kinds(found)) == ("disagree", [("option accept_narrower kept hunks", "removed", True)])


def test_a_changed_gate_result_disagrees():
    found = against_baseline(journey(gates=(GateRecord(id="P1", passed=False), GateRecord(id="T5", passed=True))))
    assert (found.verdict, kinds(found)) == ("disagree", [("gate P1", "changed", True)])
    assert (found.differences[0].baseline, found.differences[0].found) == ("passed", "failed")


def test_a_changed_templated_slot_disagrees():
    found = against_baseline(journey(templated=("option:accept.response",)))
    assert (found.verdict, kinds(found)) == ("disagree", [("templated slots", "added", True)])


def test_an_added_claim_disagrees():
    found = against_baseline(with_slot(RESPONSE.model_copy(update={"claims": ("claim_a", "claim_b", "claim_c")})))
    assert (found.verdict, kinds(found)) == ("disagree", [("slot option:accept.response claims", "added", True)])


def test_a_newly_cited_version_disagrees():
    cited = (CITED, CitationRecord(version="av_utils", start=3, end=4))
    found = against_baseline(with_slot(BEAT_CITES.model_copy(update={"citations": cited})))
    assert (found.verdict, kinds(found)) == ("disagree", [(f"slot {CUT}:merged.cites versions", "added", True)])


def test_a_changed_outcome_and_stop_disagree():
    found = against_baseline(journey(outcome="stopped", stopped="review_refused_twice", stage="compose"))
    assert found.verdict == "disagree"
    assert kinds(found) == [("outcome", "changed", True), ("stop", "changed", True)]


def test_a_changed_editorial_flag_kind_disagrees():
    found = against_baseline(journey(flags=("incoherent_order",)))
    assert kinds(found) == [("editorial flags", "added", True), ("editorial flags", "removed", True)]


def test_reordered_options_agree_and_are_reported_as_reordered():
    found = against_baseline(with_options(KEEP, ACCEPT, NARROWER))
    assert (found.verdict, kinds(found)) == ("agree", [(f"decision {CUT} options", "reordered", False)])


def test_the_same_version_cited_at_other_lines_agrees_and_is_narrowed_or_widened():
    narrowed = against_baseline(with_slot(BEAT_CITES.model_copy(update={"citations": (CitationRecord(version="av_sessions", start=11, end=13),)})))
    widened = against_baseline(with_slot(BEAT_CITES.model_copy(update={"citations": (CitationRecord(version="av_sessions", start=8, end=14),)})))
    assert (narrowed.verdict, kinds(narrowed)) == ("agree", [(f"slot {CUT}:merged.cites lines of av_sessions", "narrowed", False)])
    assert (widened.verdict, kinds(widened)) == ("agree", [(f"slot {CUT}:merged.cites lines of av_sessions", "widened", False)])


def test_different_phrasing_of_the_same_claims_agrees_with_no_difference():
    found = against_baseline(with_slot(RESPONSE.model_copy(update={"text": "Once merged, a change of port stripped the header."})))
    assert (found.verdict, found.differences) == ("agree", ())


def test_different_run_ids_and_timestamps_agree():
    def manifest(run_id: str, started: datetime) -> RunManifest:
        return RunManifest(
            id=run_id, command="build", profile="psf-requests", functions=("f",), mode="live_model", replays=None, started_at=started,
            clock=started, policy_sha256="p", prompts_sha256="q", model="m", cap_usd=0.25, spent_usd=0.16, case_format=1, tree="t",
            candidates=(), journeys=(journey(),), cases=(), requests=(),
        )

    first = manifest_build(1, manifest("build-20261121T100000", MOMENT), "complete", "")
    second = manifest_build(2, manifest("build-20261121T100500-2", datetime(2026, 11, 21, tzinfo=UTC)), "complete", "")
    assert compare((first, second)).verdict == "agree"


def test_a_spent_out_or_store_miss_build_is_incomplete_never_disagree_and_is_not_compared():
    for state in ("spent_out", "store_miss"):
        found = compare((build(1, journey()), build(2, with_options(ACCEPT)), build(3, with_options(ACCEPT, KEEP), state)))
        assert found.verdict == "incomplete"
        assert found.compared == (1, 2)
        assert {difference.build for difference in found.differences} == {2}


def test_no_complete_build_is_incomplete_with_nothing_compared():
    found = compare((build(1, journey(), "store_miss"),))
    assert (found.verdict, found.baseline, found.compared) == ("incomplete", None, ())


def test_a_missing_journey_is_removed_and_decides():
    found = compare((build(1, journey()), BuildRecord(build=2, state="complete", detail="", journeys=())))
    assert (found.verdict, kinds(found)) == ("disagree", [("journey", "removed", True)])


def test_side_by_side_marks_each_field_stable_moved_or_unsettled():
    earlier = (build(1, journey()), build(2, journey()), build(3, journey()))
    moved = (build(1, with_options(ACCEPT, KEEP)), build(2, with_options(ACCEPT, KEEP)), build(3, with_options(ACCEPT, KEEP)))
    varied = (build(1, journey()), build(2, journey(outcome="stopped")), build(3, journey()))
    by_field = {row.field: row for row in side_by_side(earlier, moved)}
    options = f"seed_psf-requests_857e9b7ac20c lineage | decision {CUT} | options"
    assert by_field[options].standing == "moved"
    assert by_field[options].earlier == ("accept, accept_narrower, keep_existing",) * 3
    assert by_field["seed_psf-requests_857e9b7ac20c lineage | gate P1"].standing == "stable"
    assert by_field["seed_psf-requests_857e9b7ac20c lineage | option accept_narrower | kept hunks"].later == ("absent",) * 3
    unsettled = {row.field: row.standing for row in side_by_side(earlier, varied)}
    assert unsettled["seed_psf-requests_857e9b7ac20c lineage | outcome"] == "unsettled"
    assert {row.field: row.standing for row in side_by_side(varied, earlier)}["seed_psf-requests_857e9b7ac20c lineage | outcome"] == "unsettled"
