from __future__ import annotations

import sys
from datetime import datetime, timezone
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.activity import (
    LoadedInvestigation,
    case_entries,
    investigation_summary,
    load_investigation,
    practice_entries,
    practice_in_progress,
    owner_investigations,
    started_summaries,
)
from app.cases import find_case
from app.cases.model import AuthoredCase
from app.checks import event_for
from app.db import Investigation, Motif
from app.evidence import current_environment
from app.identity import Database, OwnerId
from app.config import CONFIG
from app.investigation import Command, CommandRejected, InvestigationState, Kept, Reproduce, RunCheck, admit
from app.investigation_payloads import case_payload, check_detail, check_summary, investigation_payload
from app.investigation_store import (
    active_investigation,
    append_event,
    kept_event,
    owned_investigation,
    start_investigation,
)
from app.probe_runner import DEFAULT_LIMITS, ProbeRunner, RunnerBusy


router = APIRouter(prefix="/api")
RUNNER = ProbeRunner(sys.executable, DEFAULT_LIMITS)


def the_case(case_key: str) -> AuthoredCase:
    case = find_case(case_key)
    if case is None:
        raise HTTPException(status_code=404, detail="There is no authored case with that name.")
    return case


def motif_names(db: Session) -> dict[str, str]:
    return {motif.key: motif.name for motif in db.scalars(select(Motif))}


def earlier_investigations(db: Session, loaded: LoadedInvestigation) -> list[dict[str, object]]:
    """Other started investigations of the same case for this owner, so starting over never strands them."""
    others = db.scalars(
        select(Investigation)
        .where(
            Investigation.owner_id == loaded.investigation.owner_id,
            Investigation.case_key == loaded.case.key,
            Investigation.id != loaded.investigation.id,
        )
        .order_by(Investigation.created_at.desc())
    )
    summaries = [investigation_summary(load_investigation(db, other)) for other in others]
    return [summary for summary in summaries if summary["stage"] != "not_started"]


def workbench(db: Session, investigation: Investigation) -> dict[str, object]:
    loaded = load_investigation(db, investigation)
    names = motif_names(db)
    return {
        "case": case_payload(loaded.case, names[loaded.case.motif_key]),
        "investigation": investigation_payload(
            loaded.case,
            investigation,
            loaded.state,
            loaded.current,
            loaded.event_count,
            earlier_investigations(db, loaded),
        ),
    }


@router.get("/investigate")
def investigate_index(db: Database, owner_id: OwnerId):
    return {"cases": case_entries(owner_investigations(db, owner_id), motif_names(db))}


@router.get("/history")
def history(db: Database, owner_id: OwnerId):
    investigations = started_summaries(owner_investigations(db, owner_id))
    return {
        "investigations": investigations,
        "kept_count": sum(len(summary["kept"]) for summary in investigations),
        "practice": practice_entries(db, owner_id),
        "practice_in_progress": practice_in_progress(db, owner_id),
    }


@router.get("/cases/{case_key}/investigation")
def open_case(case_key: str, db: Database, owner_id: OwnerId):
    the_case(case_key)
    return workbench(db, active_investigation(db, owner_id, case_key))


@router.post("/cases/{case_key}/investigations")
def start_over(case_key: str, db: Database, owner_id: OwnerId):
    the_case(case_key)
    return workbench(db, start_investigation(db, owner_id, case_key))


@router.get("/investigations/{investigation_id}")
def open_investigation(investigation_id: str, db: Database, owner_id: OwnerId):
    return workbench(db, owned_investigation(db, owner_id, investigation_id, lock=False))


def rejection(db: Session, rejected: CommandRejected, investigation: Investigation) -> HTTPException:
    """A refusal. A stale view also carries the current state, so the page can show it without losing input."""
    if rejected.code != "stale_view":
        return HTTPException(status_code=rejected.status, detail=rejected.message)
    return HTTPException(
        status_code=rejected.status,
        detail={
            "message": rejected.message,
            "code": rejected.code,
            "reasons": list(rejected.reasons),
            "workbench": workbench(db, investigation),
        },
    )


EDITED_CODE_OFF = "Running edited code is turned off on this server. The authored snapshots still run."


def kept_edited(state: InvestigationState, check_id: str) -> bool:
    kept = state.kept_check(check_id)
    if kept is None:
        return False
    snapshot = kept.record.get("snapshot")
    return isinstance(snapshot, dict) and snapshot.get("edited") is True


def execution_policy(case: AuthoredCase, state: InvestigationState, command: Command) -> None:
    """Refuse to execute edited code when the server turns it off. Authentication never isolates execution."""
    if CONFIG.edited_code_execution:
        return
    match command:
        case RunCheck() if state.current_source(case) != case.proposed_source:
            raise CommandRejected(EDITED_CODE_OFF, status=403, code="execution_disabled")
        case Reproduce(check=check_id) if kept_edited(state, check_id):
            raise CommandRejected(EDITED_CODE_OFF, status=403, code="execution_disabled")
        case _:
            return


def apply(db: Session, owner_id: str, investigation_id: str, command: Command) -> dict[str, object]:
    """Lock, replay, admit, execute, append. Every command reaches the log through here and nowhere else."""
    investigation = owned_investigation(db, owner_id, investigation_id, lock=True)
    loaded = load_investigation(db, investigation)
    environment = current_environment()
    try:
        admit(loaded.case, loaded.state, command, environment)
        execution_policy(loaded.case, loaded.state, command)
    except CommandRejected as rejected:
        db.rollback()
        raise rejection(db, rejected, investigation) from rejected
    event_id = str(uuid4())
    at = datetime.now(timezone.utc)
    try:
        kind, payload = event_for(loaded.case, loaded.state, command, RUNNER, environment, event_id, at)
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
    owner_id: OwnerId,
):
    event = apply(db, owner_id, investigation_id, payload)
    investigation = owned_investigation(db, owner_id, investigation_id, lock=False)
    return {**workbench(db, investigation), "event": event}


def kept_with_state(db: Session, owner_id: str, check_id: str) -> tuple[LoadedInvestigation, Kept]:
    investigation, _ = kept_event(db, owner_id, check_id)
    loaded = load_investigation(db, investigation)
    kept = loaded.state.kept_check(check_id)
    assert kept is not None, "A kept event folds into a kept check."
    return loaded, kept


def detail(loaded: LoadedInvestigation, kept: Kept) -> dict[str, object]:
    return {"check": check_detail(loaded.case, kept, loaded.investigation, loaded.state, loaded.current)}


@router.get("/checks/{check_id}")
def show_check(check_id: str, db: Database, owner_id: OwnerId):
    return detail(*kept_with_state(db, owner_id, check_id))


@router.post("/checks/{check_id}/reproduce")
def reproduce_check(check_id: str, db: Database, owner_id: OwnerId):
    loaded, _ = kept_with_state(db, owner_id, check_id)
    apply(db, owner_id, loaded.investigation.id, Reproduce(kind="reproduce", check=check_id))
    return detail(*kept_with_state(db, owner_id, check_id))


def attachment(file_name: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{file_name}"'}


@router.get("/checks/{check_id}/record.json")
def export_record(check_id: str, db: Database, owner_id: OwnerId):
    loaded, kept = kept_with_state(db, owner_id, check_id)
    summary = check_summary(kept, loaded.current)
    exported = {
        **kept.record,
        "status_at_export": {
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "stale_reasons": summary["stale_reasons"],
        },
    }
    return JSONResponse(exported, headers=attachment(f"licode_check_{check_id[:8]}.json"))


@router.get("/checks/{check_id}/check.py")
def export_script(check_id: str, db: Database, owner_id: OwnerId):
    _, kept = kept_with_state(db, owner_id, check_id)
    reproduction = kept.record["reproduction"]
    assert isinstance(reproduction, dict)
    return PlainTextResponse(
        str(reproduction["script"]),
        media_type="text/x-python",
        headers=attachment(str(reproduction["file"])),
    )
