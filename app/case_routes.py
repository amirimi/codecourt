"""Case and journey routes. Reading is open to guests. Keeping a call and acknowledging need an account. A case is
addressed by its key alone, and its journey comes from the fixtures."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from app.case_reports import report_on
from app.db import Owner
from app.identity import AccountAuth, Database, OwnerId, now_utc
from app.case_payloads import attempt_payload, case_screen_payload, case_url, progress_payload, journey_payload
from app.case_progress import AttemptConflict, CallAlreadyKept, Submission, acknowledge, find_attempt, parse_zone, progress, recorded_wait, submit
from app.practice import Case, Journey, find_case, find_journey, journey_of


router = APIRouter(prefix="/api")
MAX_NOTE = 280


def learner_zone(timezone: Annotated[str | None, Header(alias="X-CodeCourt-Timezone", max_length=64)] = None) -> ZoneInfo:
    return parse_zone(timezone)


LearnerZone = Annotated[ZoneInfo, Depends(learner_zone)]


class AttemptBody(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    attempt_id: UUID
    direction: str = Field(max_length=80)
    note: str | None = Field(default=None, max_length=MAX_NOTE)
    opened_views: list[str] = Field(max_length=8)
    elapsed_ms: int = Field(ge=0)


def the_journey(journey_key: str) -> Journey:
    journey = find_journey(journey_key)
    if journey is None:
        raise HTTPException(status_code=404, detail="Journey not found")
    return journey


def the_case(case_key: str) -> Case:
    case = find_case(case_key)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    return case


def cleaned_note(note: str | None) -> str | None:
    if note is None or not note.strip():
        return None
    return note.strip()


def submission_of(case: Case, body: AttemptBody) -> Submission:
    direction = case.direction(body.direction)
    if direction is None:
        raise HTTPException(status_code=422, detail="Unknown direction")
    opened = tuple(dict.fromkeys(body.opened_views))
    if not all(case.has_view(key) for key in opened):
        raise HTTPException(status_code=422, detail="Unknown view")
    return Submission(
        client_id=str(body.attempt_id),
        direction=direction,
        note=cleaned_note(body.note),
        opened_views=opened,
        elapsed_ms=recorded_wait(body.elapsed_ms),
    )


def reused_id() -> HTTPException:
    return HTTPException(status_code=409, detail="This submission was already recorded for another case.")


def second_call() -> HTTPException:
    return HTTPException(status_code=409, detail="You already kept a call on this case.")


@router.get("/journeys/{journey_key}")
def journey_screen(journey_key: str, db: Database, owner_id: OwnerId, zone: LearnerZone) -> dict[str, object]:
    journey = the_journey(journey_key)
    summary = progress(db, owner_id, journey, zone, now_utc(), None)
    return {"journey": journey_payload(journey), "progress": progress_payload(journey, summary)}


@router.get("/cases/{case_key}")
def case_screen(case_key: str, db: Database, owner_id: OwnerId, zone: LearnerZone) -> dict[str, object]:
    case = the_case(case_key)
    owner = db.get(Owner, owner_id)
    assert owner is not None, "An authenticated credential names an existing owner."
    owner.resume_path = case_url(case)
    db.commit()
    return case_screen_payload(db, owner_id, case, zone, now_utc())


@router.post("/cases/{case_key}/attempts")
def create_attempt(case_key: str, body: AttemptBody, db: Database, auth: AccountAuth) -> dict[str, object]:
    """Keep the learner's call and return its Unwind. The same `attempt_id` always returns the call it first kept."""
    case = the_case(case_key)
    submission = submission_of(case, body)
    try:
        attempt = submit(db, auth.owner_id, case, submission, now_utc())
        db.commit()
    except AttemptConflict as conflict:
        db.rollback()
        raise reused_id() from conflict
    except CallAlreadyKept as kept:
        db.rollback()
        raise second_call() from kept
    except IntegrityError as clash:
        db.rollback()
        raise reused_id() from clash
    return {"attempt": attempt_payload(case, attempt, report_on(db, attempt))}


@router.post("/attempts/{attempt_id}/seen")
def attempt_seen(attempt_id: str, db: Database, auth: AccountAuth, zone: LearnerZone) -> dict[str, object]:
    """The page showed this call's Unwind. The first report completes the case and counts the day."""
    attempt = find_attempt(db, auth.owner_id, attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Attempt not found")
    case = the_case(attempt.case_key)
    now = now_utc()
    acknowledge(attempt, zone, now)
    db.commit()
    journey = journey_of(case)
    summary = progress(db, auth.owner_id, journey, zone, now, attempt.case_key)
    return {"progress": progress_payload(journey, summary)}
