from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal, assert_never

from pydantic import BaseModel, ConfigDict, Field

from app.cases.model import AuthoredCase, sha256_text
from app.check_script import compose_script
from app.evidence import Observed, RunIdentity, RunOutcome, outcome_from_record, stale_reasons
from app.execution import (
    Completed,
    Executed,
    Execution,
    ExecutionRejected,
    admit_execution,
    executed_from,
    reproduction_executed,
)
from app.review import Decision
from app.runtime import NATIVE_RUNTIME, Environment
from app.source_policy import SourceRejected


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
    snapshot: str
    expectation: str
    confidence: int | None
    note: str | None
    at: datetime

    @property
    def skipped(self) -> bool:
        return False


@dataclass(frozen=True)
class SkippedPrediction:
    seq: int
    snapshot: str
    at: datetime

    @property
    def skipped(self) -> bool:
        return True


@dataclass(frozen=True)
class Revision:
    seq: int
    snapshot: str
    after_run: int
    expectation: str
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
    check: str
    identity: RunIdentity
    sources: dict[str, str]
    harness: str
    regression_test: str
    executed: Executed
    duration_ms: int
    outcome: RunOutcome
    outcome_record: dict[str, object]
    at: datetime


@dataclass(frozen=True)
class DecisionRecord:
    """A review call and what it covered.

    `snapshot` is exact for every call, because edits are the only way code changes and every edit is logged.
    `basis` is the full identity the call covered. Calls recorded before bases were stored get one inferred
    from a run on the same snapshot before the call, or None when the log cannot say.
    """

    seq: int
    decision: Decision
    note: str | None
    snapshot: str
    basis: RunIdentity | None
    basis_inferred: bool
    evidence: tuple[int, ...]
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
    executed: Executed
    at: datetime


def call_reasons(decision: DecisionRecord, current: RunIdentity) -> tuple[str, ...]:
    """Why a call no longer covers the current snapshot, harness and interpreter, if it does not."""
    if decision.basis is not None:
        return stale_reasons(decision.basis, current, "call")
    if decision.snapshot != current.snapshot:
        return ("The code under review changed after this call.",)
    return ("This call was recorded before calls noted the harness and interpreter they covered.",)


@dataclass(frozen=True)
class InvestigationState:
    prediction: Prediction | SkippedPrediction | None
    revisions: tuple[Revision, ...]
    edits: tuple[Edit, ...]
    runs: tuple[Run, ...]
    decisions: tuple[DecisionRecord, ...]
    kept: tuple[Kept, ...]
    reproductions: tuple[Reproduction, ...]
    last_seq: int

    def current_source(self, case: AuthoredCase) -> str:
        if self.edits:
            return self.edits[-1].source
        return case.proposed_source

    def call_covering(self, identity: RunIdentity) -> DecisionRecord | None:
        """The latest call made on exactly this snapshot, harness and interpreter, so restoring code restores it."""
        covering = [decision for decision in self.decisions if not call_reasons(decision, identity)]
        if covering:
            return covering[-1]
        return None

    @property
    def latest_decision(self) -> DecisionRecord | None:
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

    @property
    def last_activity(self) -> datetime | None:
        moments = [
            *(entry.at for entry in self.revisions),
            *(entry.at for entry in self.edits),
            *(entry.at for entry in self.runs),
            *(entry.at for entry in self.decisions),
            *(entry.at for entry in self.kept),
        ]
        if self.prediction is not None:
            moments.append(self.prediction.at)
        if moments:
            return max(moments)
        return None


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


def inferred_basis(snapshot: str, runs: list[Run]) -> RunIdentity | None:
    """The identity of the latest earlier run on the same snapshot, which is what a legacy call was looking at."""
    same_snapshot = [run for run in runs if run.identity.snapshot == snapshot]
    if same_snapshot:
        return same_snapshot[-1].identity
    return None


def decision_from(event: Event, snapshot: str, runs: list[Run]) -> DecisionRecord:
    payload = event.payload
    recorded = payload.get("basis")
    if isinstance(recorded, dict):
        basis: RunIdentity | None = RunIdentity.from_record(recorded)
        basis_inferred = False
        evidence = tuple(int(seq) for seq in payload["evidence"])
    else:
        basis = inferred_basis(snapshot, runs)
        basis_inferred = True
        evidence = tuple(run.seq for run in runs if run.identity.snapshot == snapshot)
    return DecisionRecord(
        seq=event.seq,
        decision=payload["decision"],
        note=text_or_none(payload["note"]),
        snapshot=snapshot,
        basis=basis,
        basis_inferred=basis_inferred,
        evidence=evidence,
        at=event.created_at,
    )


def run_from(event: Event) -> Run:
    payload = event.payload
    outcome = as_dict(payload["outcome"])
    return Run(
        id=event.id,
        seq=event.seq,
        check=str(payload["check"]),
        identity=RunIdentity.from_record(as_dict(payload["identity"])),
        sources=as_dict(payload["sources"]),
        harness=str(payload["harness"]),
        regression_test=str(payload["regression_test"]),
        executed=executed_from(payload),
        duration_ms=int(payload["duration_ms"]),
        outcome=outcome_from_record(outcome),
        outcome_record=outcome,
        at=event.created_at,
    )


def fold(case: AuthoredCase, events: list[Event]) -> InvestigationState:
    """Replay the append-only event log, noting which snapshot every belief and call was formed on."""
    prediction: Prediction | SkippedPrediction | None = None
    revisions: list[Revision] = []
    edits: list[Edit] = []
    runs: list[Run] = []
    decisions: list[DecisionRecord] = []
    kept: list[Kept] = []
    reproductions: list[Reproduction] = []
    snapshot = case.snapshot_identity(case.proposed_source)
    last_seq = 0
    for event in sorted(events, key=lambda candidate: candidate.seq):
        last_seq = event.seq
        payload = event.payload
        match event.kind:
            case "predicted":
                assert prediction is None, "A second prediction reached the event log."
                prediction = Prediction(
                    seq=event.seq,
                    snapshot=snapshot,
                    expectation=str(payload["expectation"]),
                    confidence=int_or_none(payload["confidence"]),
                    note=text_or_none(payload["note"]),
                    at=event.created_at,
                )
            case "prediction_skipped":
                assert prediction is None, "A skip reached the event log after a prediction."
                prediction = SkippedPrediction(seq=event.seq, snapshot=snapshot, at=event.created_at)
            case "revised":
                revisions.append(
                    Revision(
                        seq=event.seq,
                        snapshot=snapshot,
                        after_run=int(payload["after_run"]),
                        expectation=str(payload["expectation"]),
                        confidence=int_or_none(payload["confidence"]),
                        note=text_or_none(payload["note"]),
                        at=event.created_at,
                    )
                )
            case "edited":
                edits.append(Edit(seq=event.seq, source=str(payload["source"]), at=event.created_at))
                snapshot = case.snapshot_identity(edits[-1].source)
            case "ran":
                runs.append(run_from(event))
            case "decided":
                decisions.append(decision_from(event, snapshot, runs))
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
                        executed=reproduction_executed(payload),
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
        last_seq=last_seq,
    )


Confidence = Annotated[int, Field(ge=1, le=5)]
Note = Annotated[str, Field(max_length=280)]
Key = Annotated[str, Field(min_length=1, max_length=80)]


class ViewModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class EnvironmentView(ViewModel):
    """The interpreter a page showed. Pages loaded before browser execution name no runtime, which was native."""

    implementation: Annotated[str, Field(max_length=80)]
    python: Annotated[str, Field(max_length=40)]
    platform: Annotated[str, Field(max_length=40)]
    runtime: Annotated[str, Field(max_length=80)] = NATIVE_RUNTIME


class IdentityView(ViewModel):
    snapshot: Annotated[str, Field(max_length=64)]
    comparison: Annotated[str, Field(max_length=64)]
    fixture: Annotated[str, Field(max_length=64)]
    environment: EnvironmentView


class View(ViewModel):
    """What the engineer was looking at when they acted: the last event position and the identity it showed."""

    seq: Annotated[int, Field(ge=0)]
    identity: IdentityView

    def run_identity(self) -> RunIdentity:
        return RunIdentity(
            snapshot=self.identity.snapshot,
            comparison=self.identity.comparison,
            fixture=self.identity.fixture,
            environment=Environment(
                implementation=self.identity.environment.implementation,
                python=self.identity.environment.python,
                platform=self.identity.environment.platform,
                runtime=self.identity.environment.runtime,
            ),
        )


class CommandModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    view: View | None = None


class Predict(CommandModel):
    kind: Literal["predict"]
    expectation: Key
    confidence: Confidence | None = None
    note: Note | None = None


class SkipPrediction(CommandModel):
    kind: Literal["skip_prediction"]


class Revise(CommandModel):
    kind: Literal["revise"]
    expectation: Key
    confidence: Confidence | None = None
    note: Note | None = None


class EditSource(CommandModel):
    kind: Literal["edit"]
    source: Annotated[str, Field(max_length=4_000)]


class RunCheck(CommandModel):
    kind: Literal["run"]
    check: Key
    execution: Execution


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
    execution: Execution


class Preparation(ViewModel):
    """A request for the script a run of this check would execute, made from the view the page shows."""

    check: Key
    view: View


CommandType = Predict | SkipPrediction | Revise | EditSource | RunCheck | Decide | Keep | Reproduce
Command = Annotated[CommandType, Field(discriminator="kind")]


class CommandRejected(Exception):
    def __init__(
        self,
        message: str,
        status: int = 409,
        code: str = "rejected",
        reasons: tuple[str, ...] = (),
    ) -> None:
        super().__init__(" ".join((message, *reasons)))
        self.message = message
        self.status = status
        self.code = code
        self.reasons = reasons


ViewRule = Literal["none", "identity", "identity_and_position"]


def view_rule(command: CommandType) -> ViewRule:
    """How much of the engineer's view a command depends on.

    Beliefs, calls and keeps record what was seen, so the code and every event since must be unchanged. Edits and
    runs act on the code shown, so only its identity must be unchanged. Reproduction addresses a frozen record.
    """
    match command:
        case Predict() | SkipPrediction() | Revise() | Decide() | Keep():
            return "identity_and_position"
        case EditSource() | RunCheck():
            return "identity"
        case Reproduce():
            return "none"
        case _:
            assert_never(command)


def view_reasons(rule: ViewRule, view: View, state: InvestigationState, current: RunIdentity) -> tuple[str, ...]:
    """What changed between the view a command was made from and the investigation it arrived at."""
    seen = view.run_identity()
    reasons: list[str] = []
    if seen.snapshot != current.snapshot:
        reasons.append("The code under review changed since this page was loaded.")
    if seen.comparison != current.comparison:
        reasons.append("The comparison version changed since this page was loaded.")
    if seen.fixture != current.fixture:
        reasons.append("The check harness changed since this page was loaded.")
    if seen.environment != current.environment:
        reasons.append("The Python runtime changed since this page was loaded.")
    newer = state.last_seq - view.seq
    if rule == "identity_and_position" and newer != 0:
        if newer == 1:
            reasons.append("1 newer event was recorded since this page was loaded.")
        else:
            reasons.append(f"{newer} newer events were recorded since this page was loaded.")
    return tuple(reasons)


def refuse_stale(rule: ViewRule, view: View, case: AuthoredCase, state: InvestigationState, environment: Environment) -> None:
    reasons = view_reasons(rule, view, state, current_identity(case, state, environment))
    if reasons:
        raise CommandRejected(
            "This page was out of date, so nothing was recorded. Review the current state, then submit again.",
            code="stale_view",
            reasons=reasons,
        )


def admit_view(case: AuthoredCase, state: InvestigationState, command: CommandType, environment: Environment) -> None:
    rule = view_rule(command)
    if rule == "none":
        return
    if command.view is None:
        raise CommandRejected("Send the view this command was made from.", status=422)
    refuse_stale(rule, command.view, case, state, environment)


def current_script(case: AuthoredCase, state: InvestigationState, check: str) -> str:
    """The script a run of this check executes on the saved snapshot. Drafts never reach it."""
    sources = {"proposed": state.current_source(case), "comparison": case.base_source}
    return compose_script(case.harness_source, sources, check, None, case.regression_test(check))


def current_identity(case: AuthoredCase, state: InvestigationState, environment: Environment) -> RunIdentity:
    return RunIdentity(
        snapshot=case.snapshot_identity(state.current_source(case)),
        comparison=case.comparison_identity,
        fixture=case.fixture_identity,
        environment=environment,
    )


def admit_expectation(case: AuthoredCase, expectation: str) -> None:
    if not case.has_prediction(expectation):
        raise CommandRejected("That expectation is not one this case offers.", status=422)


def admit(case: AuthoredCase, state: InvestigationState, command: CommandType, environment: Environment) -> None:
    """The single place every investigation rule is enforced before anything is executed or recorded."""
    admit_view(case, state, command, environment)
    match command:
        case Predict(expectation=expectation):
            admit_prediction(state)
            admit_expectation(case, expectation)
        case SkipPrediction():
            admit_prediction(state)
        case Revise(expectation=expectation):
            if not state.runs:
                raise CommandRejected("Revise after a check has run.")
            admit_expectation(case, expectation)
        case EditSource(source=source):
            try:
                case.logic.policy.validate(source)
            except SourceRejected as rejected:
                raise CommandRejected(str(rejected), status=422) from rejected
            if source == state.current_source(case):
                raise CommandRejected("That source is already the code under review.", status=422)
        case RunCheck(check=check, execution=execution):
            admit_check(case, state, check)
            admit_report(case, check, execution, sha256_text(current_script(case, state, check)), environment)
        case Decide():
            return
        case Keep(run=seq):
            admit_keep(case, state, seq, environment)
        case Reproduce(check=check_id, execution=execution):
            kept = state.kept_check(check_id)
            if kept is None:
                raise CommandRejected("That check is not kept in this investigation.", status=404)
            admit_reproduction(case, kept, execution, environment)
        case _:
            assert_never(command)


def admit_preparation(
    case: AuthoredCase, state: InvestigationState, preparation: Preparation, environment: Environment
) -> None:
    """The rules a run must meet, checked before the page executes anything."""
    refuse_stale("identity", preparation.view, case, state, environment)
    admit_check(case, state, preparation.check)


def admit_check(case: AuthoredCase, state: InvestigationState, check: str) -> None:
    if not case.has_check(check):
        raise CommandRejected("That check is not one this case offers.", status=422)
    if state.prediction is None:
        raise CommandRejected("Record a prediction or skip it before running a check.")


def admit_report(
    case: AuthoredCase, check: str, execution: Execution, expected_sha256: str, environment: Environment
) -> Completed | None:
    try:
        outcome = admit_execution(case, check, execution, expected_sha256, environment)
    except ExecutionRejected as rejected:
        raise CommandRejected(rejected.message, status=rejected.status, code=rejected.code) from rejected
    if isinstance(outcome, Completed):
        return outcome
    return None


def admit_reproduction(case: AuthoredCase, kept: Kept, execution: Execution, environment: Environment) -> None:
    """A reproduction ran the kept file, and its exit status agrees with its own observation."""
    reproduction = as_dict(kept.record["reproduction"])
    test = as_dict(kept.record["test"])
    completed = admit_report(case, str(test["check"]), execution, str(reproduction["script_sha256"]), environment)
    if completed is None or completed.exit_status not in (0, 1):
        return
    recorded = as_dict(as_dict(kept.record["observation"])["document"])["versions"]
    if (completed.exit_status == 0) != (completed.document["versions"] == recorded):
        raise CommandRejected(
            "The reproduction's exit status contradicts its own observation, so nothing was recorded.",
            status=422,
            code="malformed_observation",
        )


def admit_prediction(state: InvestigationState) -> None:
    if state.prediction is not None:
        raise CommandRejected("Your prediction is already recorded, and it stays as it was.")
    if state.runs:
        raise CommandRejected("A check has already run, so a prediction now would not come before evidence.")


def admit_keep(case: AuthoredCase, state: InvestigationState, seq: int, environment: Environment) -> None:
    run = state.run(seq)
    if run is None:
        raise CommandRejected(f"No run {seq} exists in this investigation.", status=404)
    if not isinstance(run.outcome, Observed):
        raise CommandRejected("That run's harness failed, so it observed nothing to keep. Run the check again.")
    if stale_reasons(run.identity, current_identity(case, state, environment), "run"):
        raise CommandRejected("That run belongs to an earlier snapshot. Run the check again to keep current evidence.")
    if any(kept.run == seq for kept in state.kept):
        raise CommandRejected("That run is already kept.")
