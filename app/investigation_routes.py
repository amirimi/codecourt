from __future__ import annotations

import sys
from collections import defaultdict
from datetime import datetime, timezone
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy.orm import Session

from app.cancellation_case import CASE_KEY, CancellationCase, load_case
from app.checks import event_for
from app.db import Investigation, Motif
from app.evidence import RunIdentity, current_environment
from app.identity import Database, Identity
from app.investigation import (
    Command,
    CommandRejected,
    InvestigationState,
    Kept,
    Reproduce,
    admit,
    current_identity,
    fold,
)
from app.investigation_payloads import case_payload, check_detail, check_summary, investigation_payload
from app.investigation_store import (
    active_investigation,
    append_event,
    events_of,
    kept_event,
    kept_events,
    owned_investigation,
    start_investigation,
)
from app.probe_runner import DEFAULT_LIMITS, ProbeRunner, RunnerBusy


router = APIRouter(prefix="/api")
RUNNER = ProbeRunner(sys.executable, DEFAULT_LIMITS)


def the_case(case_key: str) -> CancellationCase:
    if case_key != CASE_KEY:
        raise HTTPException(status_code=404, detail="Case not found")
    return load_case()


def loaded(db: Session, investigation: Investigation) -> tuple[InvestigationState, int]:
    events = events_of(db, investigation)
    last_seq = 0
    if events:
        last_seq = events[-1].seq
    return fold(events), last_seq


def workbench(db: Session, investigation: Investigation) -> dict[str, object]:
    case = the_case(investigation.case_key)
    state, last_seq = loaded(db, investigation)
    motif = db.get(Motif, case.motif_key)
    assert motif is not None, "The cancellation case names a motif the fixture seeds."
    return {
        "case": case_payload(case, motif.name),
        "investigation": investigation_payload(
            case,
            investigation,
            state,
            current_identity(case, state, current_environment()),
            last_seq,
        ),
    }


@router.get("/cases/{case_key}/investigation")
def open_case(case_key: str, db: Database, session_id: Identity):
    the_case(case_key)
    return workbench(db, active_investigation(db, session_id, case_key))


@router.post("/cases/{case_key}/investigations")
def start_over(case_key: str, db: Database, session_id: Identity):
    the_case(case_key)
    return workbench(db, start_investigation(db, session_id, case_key))


@router.get("/investigations/{investigation_id}")
def open_investigation(investigation_id: str, db: Database, session_id: Identity):
    return workbench(db, owned_investigation(db, session_id, investigation_id, lock=False))


def apply(db: Session, session_id: str, investigation_id: str, command: Command) -> dict[str, object]:
    """Lock, replay, admit, execute, append. Every command reaches the log through here and nowhere else."""
    investigation = owned_investigation(db, session_id, investigation_id, lock=True)
    case = the_case(investigation.case_key)
    state, _ = loaded(db, investigation)
    environment = current_environment()
    try:
        admit(case, state, command, environment)
    except CommandRejected as rejected:
        db.rollback()
        raise HTTPException(status_code=rejected.status, detail=rejected.message) from rejected
    event_id = str(uuid4())
    at = datetime.now(timezone.utc)
    try:
        kind, payload = event_for(case, state, command, RUNNER, environment, event_id, at)
    except RunnerBusy as busy:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(busy)) from busy
    event = append_event(db, investigation, kind, payload, event_id, at)
    return {"id": event.id, "seq": event.seq, "kind": event.kind}


@router.post("/investigations/{investigation_id}/commands")
def command(
    investigation_id: str,
    payload: Annotated[Command, Body()],
    db: Database,
    session_id: Identity,
):
    event = apply(db, session_id, investigation_id, payload)
    investigation = owned_investigation(db, session_id, investigation_id, lock=False)
    return {**workbench(db, investigation), "event": event}


def kept_with_state(
    db: Session, session_id: str, check_id: str
) -> tuple[Investigation, InvestigationState, Kept]:
    investigation, _ = kept_event(db, session_id, check_id)
    state, _ = loaded(db, investigation)
    kept = state.kept_check(check_id)
    assert kept is not None, "A kept event folds into a kept check."
    return investigation, state, kept


def current_of(investigation: Investigation, state: InvestigationState) -> RunIdentity:
    return current_identity(the_case(investigation.case_key), state, current_environment())


@router.get("/checks")
def list_checks(db: Database, session_id: Identity):
    by_investigation: dict[str, list[str]] = defaultdict(list)
    investigations: dict[str, Investigation] = {}
    for investigation, event in kept_events(db, session_id):
        by_investigation[investigation.id].append(event.id)
        investigations[investigation.id] = investigation
    summaries = []
    for investigation_id, check_ids in by_investigation.items():
        investigation = investigations[investigation_id]
        state, _ = loaded(db, investigation)
        current = current_of(investigation, state)
        for check_id in check_ids:
            kept = state.kept_check(check_id)
            assert kept is not None
            summaries.append(check_summary(kept, current))
    summaries.sort(key=lambda summary: str(summary["kept_at"]), reverse=True)
    return {"checks": summaries}


@router.get("/checks/{check_id}")
def show_check(check_id: str, db: Database, session_id: Identity):
    investigation, state, kept = kept_with_state(db, session_id, check_id)
    return {"check": check_detail(kept, investigation, state, current_of(investigation, state))}


@router.post("/checks/{check_id}/reproduce")
def reproduce_check(check_id: str, db: Database, session_id: Identity):
    investigation, _, _ = kept_with_state(db, session_id, check_id)
    apply(db, session_id, investigation.id, Reproduce(kind="reproduce", check=check_id))
    investigation, state, kept = kept_with_state(db, session_id, check_id)
    return {"check": check_detail(kept, investigation, state, current_of(investigation, state))}


def attachment(file_name: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{file_name}"'}


@router.get("/checks/{check_id}/record.json")
def export_record(check_id: str, db: Database, session_id: Identity):
    investigation, state, kept = kept_with_state(db, session_id, check_id)
    summary = check_summary(kept, current_of(investigation, state))
    exported = {
        **kept.record,
        "status_at_export": {
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "stale_reasons": summary["stale_reasons"],
        },
    }
    return JSONResponse(exported, headers=attachment(f"licode_check_{check_id[:8]}.json"))


@router.get("/checks/{check_id}/check.py")
def export_script(check_id: str, db: Database, session_id: Identity):
    _, _, kept = kept_with_state(db, session_id, check_id)
    reproduction = kept.record["reproduction"]
    assert isinstance(reproduction, dict)
    return PlainTextResponse(
        str(reproduction["script"]),
        media_type="text/x-python",
        headers=attachment(str(reproduction["file"])),
    )
