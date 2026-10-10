"""Case reports: a learner's disagreement with a case, tied to the answer it followed.

Each submission holds at most one report, and sending again replaces it, so the route is idempotent. Only an account
reports, because only an account submits. A report's note is free text like a practice reason, so it stays out of
interaction records and monitoring.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import CaseReport, Judgment, TrackAttempt
from app.identity import AccountAuth, Database, now_utc
from app.track_progress import Unsaved


ReportReason = Literal["record_wrong", "several_answers", "too_much_context", "other"]
MAX_NOTE = 600
MAX_REPORTS_PER_OWNER = 500
SubmissionId = Annotated[str, Field(min_length=1, max_length=36)]

router = APIRouter(prefix="/api")


class ReportBody(BaseModel):
    """The submission a report follows, named by exactly one id, with its reason and an optional note."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    judgment_id: SubmissionId | None = None
    attempt_id: SubmissionId | None = None
    reason: ReportReason
    note: Annotated[str, Field(max_length=MAX_NOTE)] | None = None

    @model_validator(mode="after")
    def names_one_submission(self) -> ReportBody:
        if (self.judgment_id is None) == (self.attempt_id is None):
            raise ValueError("A report names exactly one of judgment_id and attempt_id.")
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


def held_submission(db: Session, owner_id: str, body: ReportBody) -> Judgment | TrackAttempt:
    """The owner's submission this report follows, locked so two sends for it are applied one after the other."""
    found: Judgment | TrackAttempt | None
    if body.judgment_id is not None:
        found = db.scalar(
            select(Judgment).where(Judgment.id == body.judgment_id, Judgment.owner_id == owner_id).with_for_update()
        )
    else:
        found = db.scalar(
            select(TrackAttempt)
            .where(TrackAttempt.id == body.attempt_id, TrackAttempt.owner_id == owner_id)
            .with_for_update()
        )
    if found is None:
        raise SubmissionNotFound()
    return found


def report_on(db: Session, submission: Judgment | TrackAttempt) -> CaseReport | None:
    if isinstance(submission, Judgment):
        return db.scalar(select(CaseReport).where(CaseReport.judgment_id == submission.id))
    return db.scalar(select(CaseReport).where(CaseReport.attempt_id == submission.id))


def attempt_report(db: Session, attempt: TrackAttempt | Unsaved) -> CaseReport | None:
    """An attempt past the per-case cap is stored nowhere, so nothing can report on it."""
    if isinstance(attempt, Unsaved):
        return None
    return report_on(db, attempt)


def held_reports(db: Session, owner_id: str) -> int:
    return db.scalar(select(func.count()).select_from(CaseReport).where(CaseReport.owner_id == owner_id)) or 0


def save_report(db: Session, owner_id: str, body: ReportBody, now: datetime) -> CaseReport:
    """Replace the report on this submission, or add one while the owner holds fewer than the cap. The caller commits."""
    submission = held_submission(db, owner_id, body)
    note = cleaned(body.note)
    report = report_on(db, submission)
    if report is None:
        if held_reports(db, owner_id) >= MAX_REPORTS_PER_OWNER:
            raise ReportLimitReached()
        report = CaseReport(
            id=str(uuid4()),
            owner_id=owner_id,
            judgment_id=body.judgment_id,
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
            status_code=429, detail=f"You have {MAX_REPORTS_PER_OWNER} reports, the most LiCode keeps per person."
        ) from full
    db.commit()
    return {"report": report_payload(report)}
