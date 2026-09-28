from __future__ import annotations

from datetime import datetime
from typing import assert_never

from app.cases.model import AuthoredCase, sha256_text
from app.evidence import Environment, RunIdentity, interpret, outcome_record, stale_reasons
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
)
from app.probe_runner import SCRIPT_NAME, CompletedRun, HarnessFailure, ProbeRunner, RunResult, compose_script, display_command
from app.review import CONFIDENCE_LABELS, DECISION_LABELS


RECORD_FORMAT = "licode.retained-check/1"
SKIPPED_MEANING = "No prediction was recorded, so this record says nothing about prior expectation or confidence."
REQUIREMENT_BASIS = "Authored with this example. Neither the code under review nor the check was used to derive it."
LIMITS_NOTE = "The LiCode runner applies these limits. Running the exported file directly does not."


def short(identity: str) -> str:
    return identity[:7]


def snapshot_label(case: AuthoredCase, identity: str) -> str:
    if identity == case.snapshot_identity(case.proposed_source):
        return f"proposed {short(identity)}"
    return f"edited {short(identity)}"


def with_clean_exit(result: RunResult) -> RunResult:
    """A check run must exit 0. Only a reproduction uses exit status 1 to report a changed observation."""
    match result:
        case CompletedRun(exit_status=0) | HarnessFailure():
            return result
        case CompletedRun(exit_status=status, duration_ms=duration_ms, stderr=stderr):
            return HarnessFailure(
                kind="exit_status",
                detail=f"The check printed an observation but exited with status {status}.",
                exit_status=status,
                duration_ms=duration_ms,
                stderr=stderr,
            )
        case _:
            assert_never(result)


def executed_environment(result: RunResult, runner_environment: Environment) -> Environment:
    match result:
        case CompletedRun(document={"environment": dict() as reported}):
            return Environment.from_record(reported)
        case _:
            return runner_environment


def execute_check(
    case: AuthoredCase,
    state: InvestigationState,
    check: str,
    runner: ProbeRunner,
    environment: Environment,
) -> dict[str, object]:
    """Run one check against the current snapshot and return the event payload that records it."""
    sources = {"proposed": state.current_source(case), "comparison": case.base_source}
    regression_test = case.regression_test(check)
    script = compose_script(case.harness_source, sources, check, None, regression_test)
    result = with_clean_exit(runner.run(script))
    identity = RunIdentity(
        snapshot=case.snapshot_identity(sources["proposed"]),
        comparison=case.comparison_identity,
        fixture=case.fixture_identity,
        environment=executed_environment(result, environment),
    )
    return {
        "check": check,
        "identity": identity.record(),
        "sources": sources,
        "harness": case.harness_source,
        "regression_test": regression_test,
        "command": display_command(SCRIPT_NAME),
        "limits": runner.limits_record(),
        "duration_ms": result.duration_ms,
        "outcome": outcome_record(result),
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
        "command": {"argv": run.command, "limits": run.limits, "note": LIMITS_NOTE},
        "environment": run.identity.environment.record(),
        "observation": {
            "provenance": "recorded execution",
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


def reproduction_payload(kept: Kept, runner: ProbeRunner) -> dict[str, object]:
    """Run the kept file exactly as exported and record whether it printed the recorded observation."""
    reproduction = kept.record["reproduction"]
    assert isinstance(reproduction, dict)
    result = runner.run(str(reproduction["script"]))
    match result:
        case CompletedRun(exit_status=0):
            reproduced: bool | None = True
            differences: list[str] = []
        case CompletedRun(exit_status=1, stderr=stderr):
            reproduced = False
            differences = [line.strip() for line in stderr.splitlines() if line.startswith("  ")]
        case CompletedRun() | HarnessFailure():
            reproduced = None
            differences = []
        case _:
            assert_never(result)
    return {
        "check": kept.id,
        "outcome": outcome_record(result),
        "reproduced": reproduced,
        "differences": differences,
        "duration_ms": result.duration_ms,
    }


def note_text(note: str | None) -> str | None:
    if note is None or not note.strip():
        return None
    return note.strip()


def event_for(
    case: AuthoredCase,
    state: InvestigationState,
    command: CommandType,
    runner: ProbeRunner,
    environment: Environment,
    event_id: str,
    at: datetime,
) -> tuple[EventKind, dict[str, object]]:
    """Carry out an admitted command, running the harness when it asks for evidence, and describe the event."""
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
        case RunCheck(check=check):
            return "ran", execute_check(case, state, check, runner, environment)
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
        case Reproduce(check=check_id):
            kept = state.kept_check(check_id)
            assert kept is not None, "An admitted reproduction names a kept check."
            return "reproduced", reproduction_payload(kept, runner)
        case _:
            assert_never(command)
