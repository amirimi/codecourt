from __future__ import annotations

from datetime import datetime
from typing import assert_never

from app.cases.model import AuthoredCase, sha256_text
from app.check_script import compose_script
from app.evidence import RunIdentity, interpret, stale_reasons
from app.execution import (
    BrowserExecution,
    Completed,
    Execution,
    Failure,
    ServerExecution,
    browser_execution,
    executed_record,
    outcome_record,
    reported,
    with_clean_exit,
)
from app.investigation import (
    CommandType,
    Decide,
    DecisionRecord,
    EditSource,
    EventKind,
    InvestigationState,
    Keep,
    Kept,
    Predict,
    Prediction,
    Reproduce,
    Revise,
    Run,
    RunCheck,
    SkippedPrediction,
    SkipPrediction,
    call_reasons,
    current_identity,
    current_script,
)
from app.review import CONFIDENCE_LABELS, DECISION_LABELS
from app.runtime import Environment


RECORD_FORMAT = "licode.retained-check/1"
SKIPPED_MEANING = "No prediction was recorded, so this record says nothing about prior expectation or confidence."
REQUIREMENT_BASIS = "Authored with this example. Neither the code under review nor the check was used to derive it."
BROWSER_LIMITS_NOTE = "Your browser enforced these limits. Running the exported file directly does not."
BROWSER_PROVENANCE = "reported by your browser"


def short(identity: str) -> str:
    return identity[:7]


def snapshot_label(case: AuthoredCase, identity: str) -> str:
    if identity == case.snapshot_identity(case.proposed_source):
        return f"proposed {short(identity)}"
    return f"edited {short(identity)}"


def recorded_run(
    case: AuthoredCase,
    state: InvestigationState,
    check: str,
    execution: Execution,
    environment: Environment,
) -> dict[str, object]:
    """The event payload for one admitted browser run of a check on the saved snapshot."""
    sources = {"proposed": state.current_source(case), "comparison": case.base_source}
    identity = RunIdentity(
        snapshot=case.snapshot_identity(sources["proposed"]),
        comparison=case.comparison_identity,
        fixture=case.fixture_identity,
        environment=environment,
    )
    assert execution.script_sha256 == sha256_text(current_script(case, state, check)), "Admission checked the digest."
    return {
        "check": check,
        "identity": identity.record(),
        "sources": sources,
        "harness": case.harness_source,
        "regression_test": case.regression_test(check),
        "execution": executed_record(browser_execution(execution)),
        "duration_ms": execution.duration_ms,
        "outcome": outcome_record(with_clean_exit(reported(execution.result))),
    }


def scope_sentence(case: AuthoredCase, run: Run) -> str:
    return (
        f"{case.check(run.check).label} · proposed snapshot {short(run.identity.snapshot)} · "
        f"{case.scope} · {run.identity.environment.label}"
    )


def prediction_record(case: AuthoredCase, prediction: Prediction | SkippedPrediction | None) -> dict[str, object]:
    match prediction:
        case Prediction(expectation=expectation, confidence=confidence, note=note, at=at, snapshot=snapshot):
            return {
                "recorded": "before any check ran",
                "snapshot": short(snapshot),
                "expectation": expectation,
                "label": case.prediction(expectation).label,
                "confidence": confidence,
                "confidence_label": confidence_label(confidence),
                "note": note,
                "at": at.isoformat(),
            }
        case SkippedPrediction(at=at, snapshot=snapshot):
            return {"skipped": True, "meaning": SKIPPED_MEANING, "snapshot": short(snapshot), "at": at.isoformat()}
        case None:
            raise AssertionError("A check was kept without a prediction or a skip.")
        case _:
            assert_never(prediction)


def confidence_label(confidence: int | None) -> str | None:
    if confidence is None:
        return None
    return CONFIDENCE_LABELS[confidence]


def decision_record(case: AuthoredCase, decision: DecisionRecord | None) -> dict[str, object] | None:
    if decision is None:
        return None
    return {
        "decision": decision.decision,
        "label": DECISION_LABELS[decision.decision],
        "note": decision.note,
        "snapshot": snapshot_label(case, decision.snapshot),
        "at": decision.at.isoformat(),
    }


def calls_on_other_code(case: AuthoredCase, state: InvestigationState, identity: RunIdentity) -> list[dict[str, object]]:
    """Calls the engineer made that do not cover the kept run, listed so they are history and never approval."""
    return [
        {
            "label": DECISION_LABELS[decision.decision],
            "snapshot": snapshot_label(case, decision.snapshot),
            "reasons": list(call_reasons(decision, identity)),
            "at": decision.at.isoformat(),
        }
        for decision in state.decisions
        if call_reasons(decision, identity)
    ]


def browser_run(run: Run) -> BrowserExecution:
    match run.executed:
        case BrowserExecution():
            return run.executed
        case ServerExecution():
            raise AssertionError("Only a current run can be kept, and current runs execute in the browser.")
        case _:
            assert_never(run.executed)


def export_name(check_id: str) -> str:
    return f"licode_check_{check_id[:8]}.py"


def retained_record(
    case: AuthoredCase,
    state: InvestigationState,
    run: Run,
    check_id: str,
    kept_at: datetime,
) -> dict[str, object]:
    """Freeze everything needed to reproduce and re-read one check. Later events never change it."""
    document = run.outcome_record["document"]
    assert isinstance(document, dict)
    check = case.check(run.check)
    reading = interpret(case, run.check, run.outcome)
    export_script = compose_script(run.harness, run.sources, run.check, document, run.regression_test)
    file_name = export_name(check_id)
    return {
        "format": RECORD_FORMAT,
        "id": check_id,
        "kept_at": kept_at.isoformat(),
        "case": {
            "key": case.key,
            "title": case.title,
            "repository": case.repository,
            "provenance": case.provenance_label,
            "provenance_note": case.provenance_note,
        },
        "claim": {
            "question": case.question,
            "text": case.claim,
            "assumption": case.assumption,
            "scope": scope_sentence(case, run),
        },
        "requirement": {**case.requirement, "basis": REQUIREMENT_BASIS},
        "prediction": prediction_record(case, state.prediction),
        "revisions": [
            {
                "after_run": state.run_number(revision.after_run),
                "snapshot": short(revision.snapshot),
                "expectation": revision.expectation,
                "label": case.prediction(revision.expectation).label,
                "confidence_label": confidence_label(revision.confidence),
                "note": revision.note,
                "at": revision.at.isoformat(),
            }
            for revision in state.revisions
        ],
        "snapshot": {
            "identity": run.identity.snapshot,
            "reviewed_path": case.reviewed_path,
            "function": case.function,
            "files": {path: sha256_text(content) for path, content in case.tree(run.sources["proposed"]).items()},
            "edited": run.sources["proposed"] != case.proposed_source,
            "source": run.sources["proposed"],
        },
        "comparison": {
            "identity": run.identity.comparison,
            "label": case.comparison_label,
            "source": run.sources["comparison"],
        },
        "test": {
            "check": check.key,
            "label": check.label,
            "exercises": check.exercises,
            "harness_sha256": run.identity.fixture,
            "regression_test": run.regression_test,
        },
        "execution": {**executed_record(browser_run(run)), "label": run.identity.environment.label, "note": BROWSER_LIMITS_NOTE},
        "environment": run.identity.environment.record(),
        "observation": {
            "provenance": BROWSER_PROVENANCE,
            "run": state.run_number(run.seq),
            "run_id": run.id,
            "executed_at": run.at.isoformat(),
            "duration_ms": run.duration_ms,
            "exit_status": 0,
            "document": document,
        },
        "interpretation": {**reading.record(), "scope": scope_sentence(case, run)},
        "decision": decision_record(case, state.call_covering(run.identity)),
        "calls_on_other_code": calls_on_other_code(case, state, run.identity),
        "limitations": list(case.limitations),
        "reproduction": {
            "file": file_name,
            "command": f"python3 {file_name}",
            "script": export_script,
            "script_sha256": sha256_text(export_script),
        },
    }


def reproduction_payload(kept: Kept, execution: Execution) -> dict[str, object]:
    """Whether the kept file, run as exported in the browser, printed the recorded observation."""
    outcome = reported(execution.result)
    match outcome:
        case Completed(exit_status=0):
            reproduced: bool | None = True
            differences: list[str] = []
        case Completed(exit_status=1, stderr=stderr):
            reproduced = False
            differences = [line.strip() for line in stderr.splitlines() if line.startswith("  ")]
        case Completed() | Failure():
            reproduced = None
            differences = []
        case _:
            assert_never(outcome)
    return {
        "check": kept.id,
        "outcome": outcome_record(outcome),
        "reproduced": reproduced,
        "differences": differences,
        "duration_ms": execution.duration_ms,
        "execution": executed_record(browser_execution(execution)),
    }


def note_text(note: str | None) -> str | None:
    if note is None or not note.strip():
        return None
    return note.strip()


def event_for(
    case: AuthoredCase,
    state: InvestigationState,
    command: CommandType,
    environment: Environment,
    event_id: str,
    at: datetime,
) -> tuple[EventKind, dict[str, object]]:
    """Describe the event an admitted command appends. Runs and reproductions arrive already executed."""
    match command:
        case Predict(expectation=expectation, confidence=confidence, note=note):
            return "predicted", {"expectation": expectation, "confidence": confidence, "note": note_text(note)}
        case SkipPrediction():
            return "prediction_skipped", {}
        case Revise(expectation=expectation, confidence=confidence, note=note):
            return "revised", {
                "expectation": expectation,
                "confidence": confidence,
                "note": note_text(note),
                "after_run": state.runs[-1].seq,
            }
        case EditSource(source=source):
            return "edited", {"source": source}
        case RunCheck(check=check, execution=execution):
            return "ran", recorded_run(case, state, check, execution, environment)
        case Decide(decision=decision, note=note):
            identity = current_identity(case, state, environment)
            return "decided", {
                "decision": decision,
                "note": note_text(note),
                "basis": identity.record(),
                "evidence": [run.seq for run in state.runs if not stale_reasons(run.identity, identity, "run")],
            }
        case Keep(run=seq):
            run = state.run(seq)
            assert run is not None, "An admitted keep names a run that exists."
            return "kept", {"run": seq, "record": retained_record(case, state, run, event_id, at)}
        case Reproduce(check=check_id, execution=execution):
            kept = state.kept_check(check_id)
            assert kept is not None, "An admitted reproduction names a kept check."
            return "reproduced", reproduction_payload(kept, execution)
        case _:
            assert_never(command)
