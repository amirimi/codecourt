from __future__ import annotations

import difflib
from typing import assert_never
from urllib.parse import urlencode

from app.cancellation_case import CancellationCase
from app.checks import confidence_label, scope_sentence, short
from app.db import Investigation
from app.evidence import Environment, Failed, Observed, RunIdentity, interpret, stale_reasons
from app.investigation import InvestigationState, Kept, Prediction, Reproduction, Run, SkippedPrediction
from app.patches import patch_summary
from app.probe_runner import SCRIPT_NAME
from app.review import CONFIDENCE_LABELS, DECISION_LABELS


def case_payload(case: CancellationCase, motif_name: str) -> dict[str, object]:
    """Everything the workbench shows before evidence exists. No observation or verdict is in here."""
    return {
        "key": case.key,
        "title": case.title,
        "repository": case.repository,
        "provenance_label": case.provenance_label,
        "provenance_note": case.provenance_note,
        "purpose": case.purpose,
        "language": case.language,
        "reviewed_path": case.reviewed_path,
        "function": case.function,
        "question": case.question,
        "claim": case.claim,
        "ownership": case.ownership,
        "requirement": case.requirement,
        "comparison_label": case.comparison_label,
        "predictions": [{"key": key, "label": label} for key, label in case.predictions.items()],
        "confidence_labels": CONFIDENCE_LABELS,
        "checks": [
            {"key": check.key, "label": check.label, "exercises": check.exercises} for check in case.checks
        ],
        "views": [
            {
                "key": view.key,
                "label": view.label,
                "path": view.path,
                "language": view.language,
                "source": view.source,
            }
            for view in case.views
        ],
        "limitations": list(case.limitations),
        "proposed_source": case.proposed_source,
        "base_source": case.base_source,
        "rehearsal": {
            "motif_name": motif_name,
            "archive_url": f"/archive?{urlencode({'motif': motif_name})}",
        },
    }


def change_patch(case: CancellationCase, source: str) -> dict[str, object] | None:
    lines = list(
        difflib.unified_diff(
            case.base_source.splitlines(keepends=True),
            source.splitlines(keepends=True),
            n=20,
        )
    )
    if not lines:
        return None
    return patch_summary([{"path": case.reviewed_path, "diff": "".join(lines[2:])}])


def prediction_payload(
    case: CancellationCase, prediction: Prediction | SkippedPrediction | None
) -> dict[str, object] | None:
    match prediction:
        case None:
            return None
        case SkippedPrediction(seq=seq, at=at):
            return {"skipped": True, "seq": seq, "at": at.isoformat()}
        case Prediction(seq=seq, expectation=expectation, confidence=confidence, note=note, at=at):
            return {
                "skipped": False,
                "seq": seq,
                "expectation": expectation,
                "label": case.predictions[expectation],
                "confidence": confidence,
                "confidence_label": confidence_label(confidence),
                "note": note,
                "at": at.isoformat(),
            }
        case _:
            assert_never(prediction)


def outcome_payload(run: Run) -> dict[str, object]:
    match run.outcome:
        case Observed(versions=versions):
            return {"status": "completed", "versions": versions}
        case Failed(kind=kind, detail=detail, exit_status=exit_status, stderr=stderr):
            return {
                "status": "harness_failure",
                "kind": kind,
                "detail": detail,
                "exit_status": exit_status,
                "stderr": stderr,
            }
        case _:
            assert_never(run.outcome)


def run_payload(
    case: CancellationCase, run: Run, number: int, current: RunIdentity, kept: dict[int, str]
) -> dict[str, object]:
    reading = interpret(run.check, run.outcome)
    return {
        "seq": run.seq,
        "number": number,
        "id": run.id,
        "check": run.check,
        "check_label": case.check(run.check).label,
        "at": run.at.isoformat(),
        "duration_ms": run.duration_ms,
        "snapshot_short": short(run.identity.snapshot),
        "edited": run.sources["proposed"] != case.proposed_source,
        "environment_label": run.identity.environment.label,
        "stale_reasons": list(stale_reasons(run.identity, current)),
        "command": " ".join(run.command),
        "limits": run.limits,
        "outcome": outcome_payload(run),
        "interpretation": {**reading.record(), "scope": scope_sentence(case, run)},
        "kept_as": kept.get(run.seq),
    }


def environment_payload(environment: Environment) -> dict[str, str]:
    return {**environment.record(), "label": environment.label}


def investigation_payload(
    case: CancellationCase,
    investigation: Investigation,
    state: InvestigationState,
    current: RunIdentity,
    last_seq: int,
) -> dict[str, object]:
    source = state.current_source(case)
    kept = {entry.run: entry.id for entry in state.kept}
    return {
        "id": investigation.id,
        "case_key": investigation.case_key,
        "created_at": investigation.created_at.isoformat(),
        "last_seq": last_seq,
        "current": {
            "snapshot": current.snapshot,
            "snapshot_short": short(current.snapshot),
            "fixture_short": short(current.fixture),
            "edited": source != case.proposed_source,
            "source": source,
            "environment": environment_payload(current.environment),
        },
        "change": change_patch(case, source),
        "prediction": prediction_payload(case, state.prediction),
        "revisions": [
            {
                "seq": revision.seq,
                "after_run": state.run_number(revision.after_run),
                "expectation": revision.expectation,
                "label": case.predictions[revision.expectation],
                "confidence": revision.confidence,
                "confidence_label": confidence_label(revision.confidence),
                "note": revision.note,
                "at": revision.at.isoformat(),
            }
            for revision in state.revisions
        ],
        "edits": [
            {
                "seq": edit.seq,
                "snapshot_short": short(case.snapshot_identity(edit.source)),
                "restored": edit.source == case.proposed_source,
                "at": edit.at.isoformat(),
            }
            for edit in state.edits
        ],
        "runs": [
            run_payload(case, run, number, current, kept) for number, run in enumerate(state.runs, start=1)
        ],
        "decisions": [
            {
                "seq": decision.seq,
                "decision": decision.decision,
                "label": DECISION_LABELS[decision.decision],
                "note": decision.note,
                "at": decision.at.isoformat(),
            }
            for decision in state.decisions
        ],
        "kept": [
            {"id": entry.id, "run": state.run_number(entry.run), "at": entry.at.isoformat()} for entry in state.kept
        ],
    }


def recorded_identity(record: dict[str, object]) -> RunIdentity:
    snapshot = record["snapshot"]
    comparison = record["comparison"]
    test = record["test"]
    environment = record["environment"]
    assert isinstance(snapshot, dict) and isinstance(comparison, dict)
    assert isinstance(test, dict) and isinstance(environment, dict)
    return RunIdentity(
        snapshot=str(snapshot["identity"]),
        comparison=str(comparison["identity"]),
        fixture=str(test["harness_sha256"]),
        environment=Environment.from_record(environment),
    )


def check_url(check_id: str) -> str:
    return f"/checks/{check_id}"


def check_summary(kept: Kept, current: RunIdentity) -> dict[str, object]:
    record = kept.record
    interpretation = record["interpretation"]
    test = record["test"]
    case = record["case"]
    assert isinstance(interpretation, dict) and isinstance(test, dict) and isinstance(case, dict)
    return {
        "id": kept.id,
        "title": case["title"],
        "provenance": case["provenance"],
        "check_label": test["label"],
        "status": interpretation["status"],
        "reason": interpretation["reason"],
        "kept_at": kept.at.isoformat(),
        "stale_reasons": list(stale_reasons(recorded_identity(record), current)),
        "url": check_url(kept.id),
    }


def reproduction_view(reproduction: Reproduction) -> dict[str, object]:
    outcome = reproduction.outcome_record
    detail = None
    environment_label = None
    match outcome:
        case {"status": "completed", "document": {"environment": dict() as environment}}:
            environment_label = Environment.from_record(environment).label
        case {"status": "harness_failure", "detail": str() as failure}:
            detail = failure
    return {
        "seq": reproduction.seq,
        "at": reproduction.at.isoformat(),
        "reproduced": reproduction.reproduced,
        "differences": list(reproduction.differences),
        "environment_label": environment_label,
        "detail": detail,
    }


def check_detail(
    kept: Kept,
    investigation: Investigation,
    state: InvestigationState,
    current: RunIdentity,
) -> dict[str, object]:
    return {
        **check_summary(kept, current),
        "record": kept.record,
        "current_snapshot_short": short(current.snapshot),
        "reproductions": [
            reproduction_view(reproduction)
            for reproduction in state.reproductions
            if reproduction.check_id == kept.id
        ],
        "investigation_url": f"/investigate/{investigation.case_key}?investigation={investigation.id}",
        "downloads": {
            "record": f"/api/checks/{kept.id}/record.json",
            "script": f"/api/checks/{kept.id}/{SCRIPT_NAME}",
        },
    }


def pending_change_reference(case: CancellationCase, kept_count: int) -> dict[str, object]:
    return {
        "title": case.title,
        "provenance_label": case.provenance_label,
        "purpose": case.purpose,
        "url": f"/investigate/{case.key}",
        "kept_count": kept_count,
    }
