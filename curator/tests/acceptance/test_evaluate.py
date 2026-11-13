"""Quality: signals are computed for the hand-built pair, with `input_untested` true for the merged change; an editorial
flag changes no gate's result; under auto mode a plan flagged `answer_given_away` is delivered in shadow; and a reading
with Coherent answered no is not worth presenting."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel

from curator.domain.contracts import ZERO_USAGE, EditorialFlag, QualityRecord, Usage
from curator.domain.evidence_text import sha256_of
from curator.domain.families import F1
from curator.services.evaluate import (
    EditorialAnswer,
    delivery_mode,
    editorial_read,
    signals,
    untested_input_claim,
)
from curator.services.ports import ModelRequest
from tests.acceptance import edits
from tests.acceptance.edits import Run
from tests.acceptance.pair import REVIEW_4718, Journey, blob_id, blob_record, pair
from tests.golden.blobs import HEAD_4718, TESTS

PAIR = pair()


def with_test_file(journey: Journey) -> Journey:
    version, text = blob_record(HEAD_4718, TESTS, REVIEW_4718, "excerpt")
    evidence = journey.evidence
    episode = evidence.episode.model_copy(update={"versions": (*evidence.episode.versions, version)})
    return edits.with_evidence(journey, evidence.model_copy(update={"episode": episode, "texts": {**evidence.texts, sha256_of(text): text}}))


class FlaggingModel:
    """A model that flags the answer as given away, whatever it is asked."""

    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    def ask(self, request: ModelRequest, output: type[BaseModel]) -> tuple[EditorialAnswer, Usage]:
        self.requests.append(request)
        flag = EditorialFlag(flag="answer_given_away", text="This change also drops it when the scheme or port differs.")
        return EditorialAnswer(flags=(flag,)), ZERO_USAGE


def test_signals_are_computed_for_the_pair_with_input_untested_for_the_merged_change():
    journey = with_test_file(PAIR.first)
    found = signals(journey.composition.plan, journey.evidence)
    assert found.input_untested is True
    assert found.independent_report is True
    assert found.days_to_report == 11
    assert (found.options_counterfactual, found.options_from_participants) == (2, 0)
    assert found.changed_lines > 0 and found.lines_at_entry > 0
    assert found.accepted_by_project is None and "accepted_by_project" in found.missing
    second = signals(PAIR.second.composition.plan, PAIR.second.evidence)
    assert second.lines_on_request > 0
    assert second.own_tests_agree is True


def test_the_untested_input_becomes_an_absence_claim_that_resolves(policy):
    journey = with_test_file(PAIR.first)
    cut = journey.evidence.episode.cut("cut_4718")
    assert cut is not None
    probe = next(each for each in journey.evidence.episode.probes if each.id == "d1")
    claim = untested_input_claim(journey.evidence, cut, (probe,))
    assert claim is not None and claim.kind == "absence"
    assert claim.query is not None and claim.query.paths == (TESTS,) and claim.query.found is False
    journey = edits.add_claim(journey, claim)
    journey = edits.edit_plan(journey, {"central_claim": claim.id})
    lenient = F1.model_copy(update={"central_claim_kinds": frozenset({"absence"})})
    found = edits.results(Run(journey=journey, family=lenient, catalogue=(), passed=frozenset()), policy)
    assert edits.gate(found, "W2").passed
    assert blob_id(TESTS, HEAD_4718) in {version.id for version in journey.evidence.episode.versions}


def test_an_editorial_flag_changes_no_gate_result(policy):
    run = Run(journey=PAIR.first, family=F1, catalogue=(), passed=frozenset())
    before = edits.results(run, policy)
    model = FlaggingModel()
    flags, _ = editorial_read(PAIR.first.composition.plan, PAIR.first.evidence, model)
    assert [flag.flag for flag in flags] == ["answer_given_away"]
    assert edits.results(run, policy) == before
    request = model.requests[0]
    assert request.stage == "editorial"
    assert request.content.index("<before_the_decision>") < request.content.index("<after_the_decision>")
    assert "Editorial read" in request.system


def test_under_auto_mode_a_plan_that_gives_the_answer_away_is_delivered_in_shadow():
    given_away = (EditorialFlag(flag="answer_given_away", text="x"),)
    overlapping = (EditorialFlag(flag="options_overlap", text="x"),)
    assert delivery_mode("auto", given_away) == "shadow"
    assert delivery_mode("auto", (EditorialFlag(flag="incoherent_order", text="x"),)) == "shadow"
    assert delivery_mode("auto", overlapping) == "auto"
    assert delivery_mode("shadow", ()) == "shadow"


def test_a_reading_with_coherent_answered_no_is_not_worth_presenting():
    reading = QualityRecord(
        case="requests-4718-strip-authorization-header-whenever-root-url-changes",
        revision=1,
        reader="owner",
        coherent=False,
        interesting=True,
        substantive=True,
        worth_exploring=True,
        sentences=("a", "b", "c", "d"),
        on=date(2026, 11, 13),
    )
    assert not reading.worth_presenting
    assert reading.model_copy(update={"coherent": True}).worth_presenting
