from __future__ import annotations

import difflib
from typing import assert_never
from urllib.parse import urlencode

from app.cases.model import AuthoredCase, Observation
from app.checks import confidence_label, scope_sentence, short, snapshot_label
from app.db import Investigation
from app.check_script import SCRIPT_NAME
from app.evidence import Failed, Observed, RunIdentity, interpret, stale_reasons
from app.execution import BROWSER_LIMITS, BrowserExecution, Executed, ServerExecution
from app.investigation import (
    DecisionRecord,
    InvestigationState,
    Kept,
    Prediction,
    Reproduction,
    Run,
    SkippedPrediction,
    call_reasons,
)
from app.patches import patch_summary
from app.review import CONFIDENCE_LABELS, DECISION_LABELS
from app.runtime import Environment, Runtime


BROWSER_NOTE = "LiCode checked the script digest, runtime and observation shape. It cannot prove your browser ran the script."
KIB = 1024
MIB = 1024 * 1024


def workbench_url(case_key: str, investigation_id: str, run_number: int | None) -> str:
    query = {"investigation": investigation_id}
    if run_number is not None:
        query["run"] = str(run_number)
    return f"/investigate/{case_key}?{urlencode(query)}"


def rehearsal_url(motif_name: str) -> str:
    return f"/archive?{urlencode({'motif': motif_name})}"


def case_payload(case: AuthoredCase, motif_name: str) -> dict[str, object]:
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
        "assumption": case.assumption,
        "requirement": case.requirement,
        "comparison_label": case.comparison_label,
        "comparison_short": case.comparison_short,
        "predictions": [
            {"key": option.key, "label": option.label, "uncertain": option.uncertain} for option in case.predictions
        ],
        "confidence_labels": CONFIDENCE_LABELS,
        "checks": [
            {"key": check.key, "label": check.label, "exercises": check.exercises, "settles": check.settles}
            for check in case.checks
        ],
        "views": [
            {"key": view.key, "label": view.label, "path": view.path, "language": view.language, "source": view.source}
            for view in case.views
        ],
        "limitations": list(case.limitations),
        "proposed_source": case.proposed_source,
        "base_source": case.base_source,
        "rehearsal": {"motif_name": motif_name, "archive_url": rehearsal_url(motif_name)},
    }


def change_patch(case: AuthoredCase, source: str) -> dict[str, object] | None:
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


def version_rows(case: AuthoredCase, version: Observation) -> list[tuple[str, str]]:
    match version.get("status"):
        case "observed":
            return case.logic.rows(version)
        case "incomplete":
            reason = str(version["reason"])
            return [("Outcome", reason[:1].upper() + reason[1:])]
        case _:
            return [("Outcome", f"Could not run: {version.get('error')}")]


def observation_table(case: AuthoredCase, versions: dict[str, Observation]) -> list[dict[str, str]]:
    """Rows the case defines, merged across both versions, with a dash where one version has nothing to say."""
    proposed = dict(version_rows(case, versions["proposed"]))
    comparison = dict(version_rows(case, versions["comparison"]))
    labels = list(dict.fromkeys([*proposed, *comparison]))
    return [
        {"label": label, "proposed": proposed.get(label, "—"), "comparison": comparison.get(label, "—")}
        for label in labels
    ]


def trace_lines(case: AuthoredCase, version: Observation) -> list[str]:
    if version.get("status") == "observed":
        return case.logic.trace(version)
    return []


def prediction_payload(
    case: AuthoredCase, prediction: Prediction | SkippedPrediction | None, current: RunIdentity
) -> dict[str, object] | None:
    match prediction:
        case None:
            return None
        case SkippedPrediction(seq=seq, at=at, snapshot=snapshot):
            return {
                "skipped": True,
                "seq": seq,
                "snapshot": snapshot_label(case, snapshot),
                "on_current_snapshot": snapshot == current.snapshot,
                "at": at.isoformat(),
            }
        case Prediction(seq=seq, expectation=expectation, confidence=confidence, note=note, at=at, snapshot=snapshot):
            return {
                "skipped": False,
                "seq": seq,
                "snapshot": snapshot_label(case, snapshot),
                "on_current_snapshot": snapshot == current.snapshot,
                "expectation": expectation,
                "label": case.prediction(expectation).label,
                "confidence": confidence,
                "confidence_label": confidence_label(confidence),
                "note": note,
                "at": at.isoformat(),
            }
        case _:
            assert_never(prediction)


def outcome_payload(case: AuthoredCase, run: Run) -> dict[str, object]:
    match run.outcome:
        case Observed(versions=versions):
            return {
                "status": "completed",
                "versions": versions,
                "table": observation_table(case, versions),
                "trace": {name: trace_lines(case, version) for name, version in versions.items()},
            }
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


def observed_label(executed: Executed, environment: Environment) -> str:
    match executed:
        case BrowserExecution(runtime=runtime):
            return f"Observed in your browser · {runtime.label}"
        case ServerExecution():
            return f"Observed on the LiCode server · {environment.label}"
        case _:
            assert_never(executed)


def number(value: object) -> float:
    assert isinstance(value, int | float), "Recorded limits are numbers."
    return value


def limit_lines(executed: Executed) -> list[str]:
    match executed:
        case BrowserExecution(limits=limits):
            output = round(number(limits["output_bytes"]) / KIB)
            return [
                f"{number(limits['wall_clock_seconds']):g} s wall clock",
                f"{output} KiB of stdout and {output} KiB of stderr",
            ]
        case ServerExecution(limits=limits):
            return [
                f"{number(limits['wall_clock_seconds']):g} s wall clock",
                f"{number(limits['cpu_seconds']):g} s CPU",
                f"{round(number(limits['memory_bytes']) / MIB)} MiB memory",
                f"{round(number(limits['output_bytes']) / KIB)} KiB output",
            ]
        case _:
            assert_never(executed)


def execution_view(executed: Executed, environment: Environment) -> dict[str, object]:
    """Where a run executed, what bounded it, and how far LiCode can vouch for it, in the words every page uses."""
    match executed:
        case BrowserExecution():
            where = "browser"
            command = None
            note: str | None = BROWSER_NOTE
        case ServerExecution(command=argv):
            where = "server"
            command = " ".join(argv)
            note = None
        case _:
            assert_never(executed)
    return {
        "where": where,
        "label": observed_label(executed, environment),
        "limits": limit_lines(executed),
        "command": command,
        "note": note,
    }


def recorded_executed(record: dict[str, object]) -> Executed:
    """Where a kept run executed. Records kept before browser execution carry the server's command instead."""
    match record:
        case {"execution": {"where": "browser", "runtime": dict() as runtime, "script_sha256": str() as digest, "limits": dict() as limits}}:
            return BrowserExecution(runtime=Runtime.from_record(runtime), script_sha256=digest, limits=limits)
        case {"command": {"argv": list() as argv, "limits": dict() as limits}}:
            return ServerExecution(command=tuple(str(part) for part in argv), limits=limits)
        case _:
            raise AssertionError("A kept record names where its run executed.")


def run_payload(
    case: AuthoredCase, run: Run, number: int, current: RunIdentity, kept: dict[int, str]
) -> dict[str, object]:
    reading = interpret(case, run.check, run.outcome)
    return {
        "seq": run.seq,
        "number": number,
        "id": run.id,
        "check": run.check,
        "check_label": case.check(run.check).label,
        "settles": case.check(run.check).settles,
        "at": run.at.isoformat(),
        "duration_ms": run.duration_ms,
        "snapshot_short": short(run.identity.snapshot),
        "snapshot": snapshot_label(case, run.identity.snapshot),
        "edited": run.sources["proposed"] != case.proposed_source,
        "executed_source": run.sources["proposed"],
        "execution": execution_view(run.executed, run.identity.environment),
        "stale_reasons": list(stale_reasons(run.identity, current, "run")),
        "outcome": outcome_payload(case, run),
        "interpretation": {**reading.record(), "scope": scope_sentence(case, run)},
        "kept_as": kept.get(run.seq),
    }


def decision_payload(
    case: AuthoredCase, state: InvestigationState, decision: DecisionRecord, current: RunIdentity
) -> dict[str, object]:
    reasons = call_reasons(decision, current)
    return {
        "seq": decision.seq,
        "decision": decision.decision,
        "label": DECISION_LABELS[decision.decision],
        "note": decision.note,
        "snapshot": snapshot_label(case, decision.snapshot),
        "covers_current": not reasons,
        "reasons": list(reasons),
        "basis": basis_description(decision),
        "evidence_runs": [state.run_number(seq) for seq in decision.evidence if state.run(seq) is not None],
        "at": decision.at.isoformat(),
    }


def basis_description(decision: DecisionRecord) -> str:
    if not decision.basis_inferred:
        return "recorded"
    if decision.basis is None:
        return "unknown"
    return "inferred"


def call_state(case: AuthoredCase, state: InvestigationState, current: RunIdentity) -> dict[str, object]:
    """Which call, if any, covers the code under review now, and what evidence arrived after it."""
    covering = state.call_covering(current)
    latest = state.latest_decision
    if covering is not None:
        newer = [
            state.run_number(run.seq)
            for run in state.runs
            if run.seq > covering.seq and not stale_reasons(run.identity, current, "run")
        ]
        return {"status": "current", "call": covering.seq, "newer_evidence_runs": newer}
    if latest is not None:
        return {"status": "needs_reaffirmation", "call": latest.seq, "newer_evidence_runs": []}
    return {"status": "none", "call": None, "newer_evidence_runs": []}


def environment_payload(environment: Environment) -> dict[str, str]:
    return {**environment.record(), "label": environment.label}


def investigation_payload(
    case: AuthoredCase,
    investigation: Investigation,
    state: InvestigationState,
    current: RunIdentity,
    last_seq: int,
    earlier: list[dict[str, object]],
) -> dict[str, object]:
    source = state.current_source(case)
    kept = {entry.run: entry.id for entry in state.kept}
    return {
        "id": investigation.id,
        "case_key": investigation.case_key,
        "created_at": investigation.created_at.isoformat(),
        "last_seq": last_seq,
        "url": workbench_url(case.key, investigation.id, None),
        "view": {"seq": state.last_seq, "identity": current.record()},
        "current": {
            "snapshot": current.snapshot,
            "snapshot_short": short(current.snapshot),
            "snapshot_label": snapshot_label(case, current.snapshot),
            "fixture_short": short(current.fixture),
            "edited": source != case.proposed_source,
            "source": source,
            "environment": environment_payload(current.environment),
        },
        "change": change_patch(case, source),
        "prediction": prediction_payload(case, state.prediction, current),
        "revisions": [
            {
                "seq": revision.seq,
                "after_run": state.run_number(revision.after_run),
                "snapshot": snapshot_label(case, revision.snapshot),
                "on_current_snapshot": revision.snapshot == current.snapshot,
                "expectation": revision.expectation,
                "label": case.prediction(revision.expectation).label,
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
                "snapshot": snapshot_label(case, case.snapshot_identity(edit.source)),
                "restored": edit.source == case.proposed_source,
                "at": edit.at.isoformat(),
            }
            for edit in state.edits
        ],
        "runs": [
            run_payload(case, run, number, current, kept) for number, run in enumerate(state.runs, start=1)
        ],
        "decisions": [decision_payload(case, state, decision, current) for decision in state.decisions],
        "call": call_state(case, state, current),
        "kept": [
            {"id": entry.id, "run": state.run_number(entry.run), "at": entry.at.isoformat(), "url": check_url(entry.id)}
            for entry in state.kept
        ],
        "earlier": earlier,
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
        "case_key": case["key"],
        "title": case["title"],
        "provenance": case["provenance"],
        "check_label": test["label"],
        "status": interpretation["status"],
        "reason": interpretation["reason"],
        "kept_at": kept.at.isoformat(),
        "stale_reasons": list(stale_reasons(recorded_identity(kept.record), current, "check")),
        "url": check_url(kept.id),
    }


def reproduction_place(reproduction: Reproduction) -> str:
    match reproduction.executed:
        case BrowserExecution(runtime=runtime):
            return f"in your browser · {runtime.label}"
        case ServerExecution():
            match reproduction.outcome_record:
                case {"status": "completed", "document": {"environment": dict() as environment}}:
                    return f"on the LiCode server · {Environment.from_record(environment).label}"
                case _:
                    return "on the LiCode server"
        case _:
            assert_never(reproduction.executed)


def reproduction_view(reproduction: Reproduction) -> dict[str, object]:
    detail = None
    match reproduction.outcome_record:
        case {"status": "harness_failure", "detail": str() as failure}:
            detail = failure
    return {
        "seq": reproduction.seq,
        "at": reproduction.at.isoformat(),
        "reproduced": reproduction.reproduced,
        "differences": list(reproduction.differences),
        "place": reproduction_place(reproduction),
        "detail": detail,
    }


def binding(status: str, snapshot: str | None, reasons: list[str]) -> dict[str, object]:
    return {"status": status, "snapshot": snapshot, "reasons": reasons}


def call_binding(case: AuthoredCase, state: InvestigationState, kept: Kept) -> dict[str, object]:
    """How much the log establishes about whether the call in a kept record covered the kept code.

    Records kept after calls were bound carry only a covering call. Earlier records copied the latest call
    whatever it covered, so the log is read. The snapshot of any logged call is exact. Its harness and
    interpreter are known only when recorded or inferable, and an unknown context is said to be unknown.
    """
    record = kept.record
    decision = record.get("decision")
    if not isinstance(decision, dict):
        return binding("none", None, [])
    if "calls_on_other_code" in record:
        return binding("covers", str(decision.get("snapshot")), [])
    made = next((entry for entry in state.decisions if entry.at.isoformat() == decision.get("at")), None)
    if made is None:
        return binding("unknown", None, ["The call named in this record cannot be found in the investigation log."])
    run = state.run(kept.run)
    assert run is not None, "A kept check names a run in its investigation."
    snapshot = snapshot_label(case, made.snapshot)
    if made.snapshot != run.identity.snapshot:
        return binding("other_code", snapshot, [])
    if made.basis is None:
        return binding(
            "same_code_unknown_context",
            snapshot,
            ["The harness and interpreter this call covered were never recorded."],
        )
    reasons = list(stale_reasons(made.basis, run.identity, "call"))
    if reasons:
        return binding("other_context", snapshot, reasons)
    return binding("covers", snapshot, [])


def check_detail(
    case: AuthoredCase,
    kept: Kept,
    investigation: Investigation,
    state: InvestigationState,
    current: RunIdentity,
) -> dict[str, object]:
    observation = kept.record["observation"]
    assert isinstance(observation, dict)
    document = observation["document"]
    assert isinstance(document, dict)
    versions = document["versions"]
    assert isinstance(versions, dict)
    environment = kept.record["environment"]
    assert isinstance(environment, dict)
    return {
        **check_summary(kept, current),
        "record": kept.record,
        "execution": execution_view(recorded_executed(kept.record), Environment.from_record(environment)),
        "limits": BROWSER_LIMITS,
        "table": observation_table(case, versions),
        "comparison_short": case.comparison_short,
        "call_binding": call_binding(case, state, kept),
        "current_snapshot_short": short(current.snapshot),
        "reproductions": [
            reproduction_view(reproduction)
            for reproduction in state.reproductions
            if reproduction.check_id == kept.id
        ],
        "investigation_url": workbench_url(case.key, investigation.id, state.run_number(kept.run)),
        "downloads": {
            "record": f"/api/checks/{kept.id}/record.json",
            "script": f"/api/checks/{kept.id}/{SCRIPT_NAME}",
        },
    }
