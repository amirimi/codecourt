from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal, assert_never

from pydantic import BaseModel, ConfigDict, Field

from app.cancellation_case import CancellationCase, CheckKey, Expectation
from app.evidence import Environment, RunIdentity, RunOutcome, Observed, outcome_from_record, stale_reasons
from app.review import Decision
from app.source_policy import SourceRejected, validate_run_request


EventKind = Literal["predicted", "prediction_skipped", "revised", "edited", "ran", "decided", "kept", "reproduced"]


@dataclass(frozen=True)
class Event:
    id: str
    seq: int
    kind: EventKind
    payload: dict[str, object]
    created_at: datetime


@dataclass(frozen=True)
class Prediction:
    seq: int
    expectation: Expectation
    confidence: int | None
    note: str | None
    at: datetime

    @property
    def skipped(self) -> bool:
        return False


@dataclass(frozen=True)
class SkippedPrediction:
    seq: int
    at: datetime

    @property
    def skipped(self) -> bool:
        return True


@dataclass(frozen=True)
class Revision:
    seq: int
    after_run: int
    expectation: Expectation
    confidence: int | None
    note: str | None
    at: datetime


@dataclass(frozen=True)
class Edit:
    seq: int
    source: str
    at: datetime


@dataclass(frozen=True)
class Run:
    id: str
    seq: int
    check: CheckKey
    identity: RunIdentity
    sources: dict[str, str]
    harness: str
    regression_test: str
    command: list[str]
    limits: dict[str, object]
    duration_ms: int
    outcome: RunOutcome
    outcome_record: dict[str, object]
    at: datetime


@dataclass(frozen=True)
class DecisionRecord:
    seq: int
    decision: Decision
    note: str | None
    at: datetime


@dataclass(frozen=True)
class Kept:
    id: str
    seq: int
    run: int
    record: dict[str, object]
    at: datetime


@dataclass(frozen=True)
class Reproduction:
    seq: int
    check_id: str
    outcome_record: dict[str, object]
    reproduced: bool | None
    differences: tuple[str, ...]
    at: datetime


@dataclass(frozen=True)
class InvestigationState:
    prediction: Prediction | SkippedPrediction | None
    revisions: tuple[Revision, ...]
    edits: tuple[Edit, ...]
    runs: tuple[Run, ...]
    decisions: tuple[DecisionRecord, ...]
    kept: tuple[Kept, ...]
    reproductions: tuple[Reproduction, ...]

    def current_source(self, case: CancellationCase) -> str:
        if self.edits:
            return self.edits[-1].source
        return case.proposed_source

    @property
    def current_decision(self) -> DecisionRecord | None:
        if self.decisions:
            return self.decisions[-1]
        return None

    def run(self, seq: int) -> Run | None:
        return next((run for run in self.runs if run.seq == seq), None)

    def run_number(self, seq: int) -> int:
        """The ordinal an engineer reads, where the first run is run 1 whatever else was logged before it."""
        return next(index for index, run in enumerate(self.runs, start=1) if run.seq == seq)

    def kept_check(self, check_id: str) -> Kept | None:
        return next((kept for kept in self.kept if kept.id == check_id), None)


def text_or_none(value: object) -> str | None:
    if value is None:
        return None
    return str(value)


def int_or_none(value: object) -> int | None:
    if value is None:
        return None
    assert isinstance(value, int)
    return value


def as_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def fold(events: list[Event]) -> InvestigationState:
    """Replay the append-only event log into the investigation it describes."""
    prediction: Prediction | SkippedPrediction | None = None
    revisions: list[Revision] = []
    edits: list[Edit] = []
    runs: list[Run] = []
    decisions: list[DecisionRecord] = []
    kept: list[Kept] = []
    reproductions: list[Reproduction] = []
    for event in sorted(events, key=lambda candidate: candidate.seq):
        payload = event.payload
        match event.kind:
            case "predicted":
                assert prediction is None, "A second prediction reached the event log."
                prediction = Prediction(
                    seq=event.seq,
                    expectation=payload["expectation"],
                    confidence=int_or_none(payload["confidence"]),
                    note=text_or_none(payload["note"]),
                    at=event.created_at,
                )
            case "prediction_skipped":
                assert prediction is None, "A skip reached the event log after a prediction."
                prediction = SkippedPrediction(seq=event.seq, at=event.created_at)
            case "revised":
                revisions.append(
                    Revision(
                        seq=event.seq,
                        after_run=int(payload["after_run"]),
                        expectation=payload["expectation"],
                        confidence=int_or_none(payload["confidence"]),
                        note=text_or_none(payload["note"]),
                        at=event.created_at,
                    )
                )
            case "edited":
                edits.append(Edit(seq=event.seq, source=str(payload["source"]), at=event.created_at))
            case "ran":
                outcome = as_dict(payload["outcome"])
                runs.append(
                    Run(
                        id=event.id,
                        seq=event.seq,
                        check=payload["check"],
                        identity=RunIdentity.from_record(as_dict(payload["identity"])),
                        sources=as_dict(payload["sources"]),
                        harness=str(payload["harness"]),
                        regression_test=str(payload["regression_test"]),
                        command=list(payload["command"]),
                        limits=as_dict(payload["limits"]),
                        duration_ms=int(payload["duration_ms"]),
                        outcome=outcome_from_record(outcome),
                        outcome_record=outcome,
                        at=event.created_at,
                    )
                )
            case "decided":
                decisions.append(
                    DecisionRecord(
                        seq=event.seq,
                        decision=payload["decision"],
                        note=text_or_none(payload["note"]),
                        at=event.created_at,
                    )
                )
            case "kept":
                kept.append(
                    Kept(
                        id=event.id,
                        seq=event.seq,
                        run=int(payload["run"]),
                        record=as_dict(payload["record"]),
                        at=event.created_at,
                    )
                )
            case "reproduced":
                reproduced = payload["reproduced"]
                assert reproduced is None or isinstance(reproduced, bool)
                reproductions.append(
                    Reproduction(
                        seq=event.seq,
                        check_id=str(payload["check"]),
                        outcome_record=as_dict(payload["outcome"]),
                        reproduced=reproduced,
                        differences=tuple(payload["differences"]),
                        at=event.created_at,
                    )
                )
            case _:
                assert_never(event.kind)
    return InvestigationState(
        prediction=prediction,
        revisions=tuple(revisions),
        edits=tuple(edits),
        runs=tuple(runs),
        decisions=tuple(decisions),
        kept=tuple(kept),
        reproductions=tuple(reproductions),
    )


Confidence = Annotated[int, Field(ge=1, le=5)]
Note = Annotated[str, Field(max_length=280)]


class CommandModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Predict(CommandModel):
    kind: Literal["predict"]
    expectation: Expectation
    confidence: Confidence | None = None
    note: Note | None = None


class SkipPrediction(CommandModel):
    kind: Literal["skip_prediction"]


class Revise(CommandModel):
    kind: Literal["revise"]
    expectation: Expectation
    confidence: Confidence | None = None
    note: Note | None = None


class EditSource(CommandModel):
    kind: Literal["edit"]
    source: Annotated[str, Field(max_length=4_000)]


class RunCheck(CommandModel):
    kind: Literal["run"]
    check: CheckKey


class Decide(CommandModel):
    kind: Literal["decide"]
    decision: Decision
    note: Note | None = None


class Keep(CommandModel):
    kind: Literal["keep"]
    run: int


class Reproduce(CommandModel):
    kind: Literal["reproduce"]
    check: str


Command = Annotated[
    Predict | SkipPrediction | Revise | EditSource | RunCheck | Decide | Keep | Reproduce,
    Field(discriminator="kind"),
]


class CommandRejected(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def current_identity(case: CancellationCase, state: InvestigationState, environment: Environment) -> RunIdentity:
    return RunIdentity(
        snapshot=case.snapshot_identity(state.current_source(case)),
        comparison=case.comparison_identity,
        fixture=case.fixture_identity,
        environment=environment,
    )


def admit(
    case: CancellationCase,
    state: InvestigationState,
    command: Predict | SkipPrediction | Revise | EditSource | RunCheck | Decide | Keep | Reproduce,
    environment: Environment,
) -> None:
    """The single place every investigation rule is enforced before anything is executed or recorded."""
    match command:
        case Predict() | SkipPrediction():
            if state.prediction is not None:
                raise CommandRejected("Your prediction is already recorded, and it stays as it was.")
            if state.runs:
                raise CommandRejected("A check has already run, so a prediction now would not come before evidence.")
        case Revise():
            if not state.runs:
                raise CommandRejected("Revise after a check has run.")
        case EditSource(source=source):
            try:
                validate_run_request(source)
            except SourceRejected as rejected:
                raise CommandRejected(str(rejected), status=422) from rejected
            if source == state.current_source(case):
                raise CommandRejected("That source is already the code under review.", status=422)
        case RunCheck():
            if state.prediction is None:
                raise CommandRejected("Record a prediction or skip it before running a check.")
        case Decide():
            return
        case Keep(run=seq):
            admit_keep(case, state, seq, environment)
        case Reproduce(check=check_id):
            if state.kept_check(check_id) is None:
                raise CommandRejected("That check is not kept in this investigation.", status=404)
        case _:
            assert_never(command)


def admit_keep(case: CancellationCase, state: InvestigationState, seq: int, environment: Environment) -> None:
    run = state.run(seq)
    if run is None:
        raise CommandRejected(f"No run {seq} exists in this investigation.", status=404)
    if not isinstance(run.outcome, Observed):
        raise CommandRejected("That run's harness failed, so it observed nothing to keep. Run the check again.")
    if stale_reasons(run.identity, current_identity(case, state, environment)):
        raise CommandRejected("That run belongs to an earlier snapshot. Run the check again to keep current evidence.")
    if any(kept.run == seq for kept in state.kept):
        raise CommandRejected("That run is already kept.")
