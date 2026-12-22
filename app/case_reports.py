"""Case reports: a learner's disagreement with a case, tied to the call it followed.

Each call holds at most one report, and sending again replaces it, so the route is idempotent. Only an account
reports, because only an account submits. A report's note is free text, so it stays out of interaction records and
monitoring.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import CaseAttempt, CaseReport
from app.identity import AccountAuth, Database, now_utc


ReportReason = Literal["record_wrong", "too_much_context", "other"]
MAX_NOTE = 600
MAX_REPORTS_PER_OWNER = 500
SubmissionId = Annotated[str, Field(min_length=1, max_length=36)]

router = APIRouter(prefix="/api")


class ReportBody(BaseModel):
    """The call a report follows, with its reason and an optional note."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    attempt_id: SubmissionId
    reason: ReportReason
    note: Annotated[str, Field(max_length=MAX_NOTE)] | None = None

    @model_validator(mode="after")
    def other_has_a_note(self) -> ReportBody:
        if self.reason == "other" and cleaned(self.note) is None:
            raise ValueError("A report for another reason needs a note.")
        return self


class SubmissionNotFound(Exception):
    pass


class ReportLimitReached(Exception):
    pass


def cleaned(note: str | None) -> str | None:
    if note is None or not note.strip():
        return None
    return note.strip()


def held_submission(db: Session, owner_id: str, body: ReportBody) -> CaseAttempt:
    """The owner's call this report follows, locked so two sends for it are applied one after the other."""
    found = db.scalar(
        select(CaseAttempt).where(CaseAttempt.id == body.attempt_id, CaseAttempt.owner_id == owner_id).with_for_update()
    )
    if found is None:
        raise SubmissionNotFound()
    return found


def report_on(db: Session, submission: CaseAttempt) -> CaseReport | None:
    return db.scalar(select(CaseReport).where(CaseReport.attempt_id == submission.id))


def held_reports(db: Session, owner_id: str) -> int:
    return db.scalar(select(func.count()).select_from(CaseReport).where(CaseReport.owner_id == owner_id)) or 0


def save_report(db: Session, owner_id: str, body: ReportBody, now: datetime) -> CaseReport:
    """Replace the report on this call, or add one while the owner holds fewer than the cap. The caller commits."""
    submission = held_submission(db, owner_id, body)
    note = cleaned(body.note)
    report = report_on(db, submission)
    if report is None:
        if held_reports(db, owner_id) >= MAX_REPORTS_PER_OWNER:
            raise ReportLimitReached()
        report = CaseReport(
            id=str(uuid4()),
            owner_id=owner_id,
            attempt_id=body.attempt_id,
            reason=body.reason,
            note=note,
            created_at=now,
            updated_at=now,
        )
        db.add(report)
    elif (report.reason, report.note) != (body.reason, note):
        report.reason = body.reason
        report.note = note
        report.updated_at = now
    db.flush()
    return report


def report_payload(report: CaseReport | None) -> dict[str, object] | None:
    if report is None:
        return None
    return {"reason": report.reason, "note": report.note}


@router.put("/reports")
def put_report(body: ReportBody, db: Database, auth: AccountAuth) -> dict[str, object]:
    """Keep the learner's report on one of their own answers. Sending the same report again changes nothing."""
    try:
        report = save_report(db, auth.owner_id, body, now_utc())
    except SubmissionNotFound as missing:
        db.rollback()
        raise HTTPException(status_code=404, detail="That answer was not found.") from missing
    except ReportLimitReached as full:
        db.rollback()
        raise HTTPException(
            status_code=429, detail=f"You have {MAX_REPORTS_PER_OWNER} reports, the most CodeCourt keeps per person."
        ) from full
    db.commit()
    return {"report": report_payload(report)}
