from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import Investigation, InvestigationEvent
from app.investigation import Event, EventKind


def start_investigation(db: Session, session_id: str, case_key: str) -> Investigation:
    investigation = Investigation(
        id=str(uuid4()),
        session_id=session_id,
        case_key=case_key,
        created_at=datetime.now(timezone.utc),
    )
    db.add(investigation)
    db.commit()
    return investigation


def active_investigation(db: Session, session_id: str, case_key: str) -> Investigation:
    """The session's latest investigation of this case, started on first open even when opened twice at once."""
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"{session_id}:{case_key}"))))
    latest = db.scalar(
        select(Investigation)
        .where(Investigation.session_id == session_id, Investigation.case_key == case_key)
        .order_by(Investigation.created_at.desc())
        .limit(1)
    )
    if latest is None:
        return start_investigation(db, session_id, case_key)
    db.commit()
    return latest


def owned_investigation(db: Session, session_id: str, investigation_id: str, lock: bool) -> Investigation:
    statement = select(Investigation).where(
        Investigation.id == investigation_id,
        Investigation.session_id == session_id,
    )
    if lock:
        statement = statement.with_for_update()
    investigation = db.scalar(statement)
    if investigation is None:
        raise HTTPException(status_code=404, detail="Investigation not found")
    return investigation


def events_of(db: Session, investigation: Investigation) -> list[Event]:
    rows = db.scalars(
        select(InvestigationEvent)
        .where(InvestigationEvent.investigation_id == investigation.id)
        .order_by(InvestigationEvent.seq)
    )
    return [
        Event(id=row.id, seq=row.seq, kind=row.kind, payload=row.payload, created_at=row.created_at)
        for row in rows
    ]


def append_event(
    db: Session,
    investigation: Investigation,
    kind: EventKind,
    payload: dict[str, object],
    event_id: str,
    created_at: datetime,
) -> Event:
    """Append at the next position. Callers hold the investigation row lock, so positions never collide."""
    last = db.scalar(
        select(func.max(InvestigationEvent.seq)).where(InvestigationEvent.investigation_id == investigation.id)
    )
    row = InvestigationEvent(
        id=event_id,
        investigation_id=investigation.id,
        seq=(last or 0) + 1,
        kind=kind,
        payload=payload,
        created_at=created_at,
    )
    db.add(row)
    db.commit()
    return Event(id=row.id, seq=row.seq, kind=kind, payload=payload, created_at=created_at)


def kept_event(db: Session, session_id: str, check_id: str) -> tuple[Investigation, InvestigationEvent]:
    row = db.execute(
        select(Investigation, InvestigationEvent)
        .join(InvestigationEvent, InvestigationEvent.investigation_id == Investigation.id)
        .where(
            Investigation.session_id == session_id,
            InvestigationEvent.id == check_id,
            InvestigationEvent.kind == "kept",
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Kept check not found")
    return row[0], row[1]


def kept_events(db: Session, session_id: str) -> list[tuple[Investigation, InvestigationEvent]]:
    rows = db.execute(
        select(Investigation, InvestigationEvent)
        .join(InvestigationEvent, InvestigationEvent.investigation_id == Investigation.id)
        .where(Investigation.session_id == session_id, InvestigationEvent.kind == "kept")
        .order_by(InvestigationEvent.created_at.desc())
    ).all()
    return [(investigation, event) for investigation, event in rows]
