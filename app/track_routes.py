"""Track routes. Reading is open to guests. Submitting and acknowledging need an account, as practice judgments do."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from app.case_reports import attempt_report
from app.db import Owner
from app.identity import AccountAuth, Database, OwnerId, now_utc
from app.track_payloads import attempt_payload, case_screen_payload, progress_payload, track_payload
from app.track_progress import AttemptConflict, Submission, acknowledge, find_attempt, parse_zone, progress, submit
from app.tracks import Track, TrackCase, find_track


router = APIRouter(prefix="/api/tracks")


def learner_zone(timezone: Annotated[str | None, Header(alias="X-LiCode-Timezone", max_length=64)] = None) -> ZoneInfo:
    return parse_zone(timezone)


LearnerZone = Annotated[ZoneInfo, Depends(learner_zone)]


class AttemptBody(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    attempt_id: UUID
    answer: str = Field(max_length=80)
    hint_open: bool
    opened_views: list[str] = Field(max_length=8)
    elapsed_ms: int = Field(ge=0, le=3_600_000)


def the_track(track_key: str) -> Track:
    track = find_track(track_key)
    if track is None:
        raise HTTPException(status_code=404, detail="Track not found")
    return track


def the_case(track: Track, case_key: str) -> TrackCase:
    case = track.case(case_key)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    return case


def submission_of(case: TrackCase, body: AttemptBody) -> Submission:
    answer = case.answer(body.answer)
    if answer is None:
        raise HTTPException(status_code=422, detail="Unknown answer")
    opened = tuple(dict.fromkeys(body.opened_views))
    if not all(case.has_view(key) for key in opened):
        raise HTTPException(status_code=422, detail="Unknown view")
    return Submission(
        client_id=str(body.attempt_id),
        answer=answer,
        hint_open=body.hint_open,
        opened_views=opened,
        elapsed_ms=body.elapsed_ms,
    )


def reused_id() -> HTTPException:
    return HTTPException(status_code=409, detail="This submission was already recorded for another case.")


@router.get("/{track_key}")
def track_screen(track_key: str, db: Database, owner_id: OwnerId, zone: LearnerZone) -> dict[str, object]:
    track = the_track(track_key)
    summary = progress(db, owner_id, track, zone, now_utc(), None)
    return {"track": track_payload(track), "progress": progress_payload(track, summary)}


@router.get("/{track_key}/cases/{case_key}")
def case_screen(track_key: str, case_key: str, db: Database, owner_id: OwnerId, zone: LearnerZone) -> dict[str, object]:
    track = the_track(track_key)
    case = the_case(track, case_key)
    owner = db.get(Owner, owner_id)
    assert owner is not None, "An authenticated credential names an existing owner."
    owner.resume_path = f"/tracks/{track.key}/{case.key}"
    db.commit()
    return case_screen_payload(db, owner_id, track, case, zone, now_utc())


@router.post("/{track_key}/cases/{case_key}/attempts")
def create_attempt(track_key: str, case_key: str, body: AttemptBody, db: Database, auth: AccountAuth) -> dict[str, object]:
    """Record an answer and return its result. The same `attempt_id` always returns the attempt it first made."""
    track = the_track(track_key)
    case = the_case(track, case_key)
    submission = submission_of(case, body)
    try:
        attempt = submit(db, auth.owner_id, track, case, submission, now_utc())
        db.commit()
    except AttemptConflict as conflict:
        db.rollback()
        raise reused_id() from conflict
    except IntegrityError as clash:
        db.rollback()
        raise reused_id() from clash
    return {"attempt": attempt_payload(case, attempt, attempt_report(db, attempt))}


@router.post("/{track_key}/attempts/{attempt_id}/seen")
def attempt_seen(track_key: str, attempt_id: str, db: Database, auth: AccountAuth, zone: LearnerZone) -> dict[str, object]:
    """The page showed this attempt's feedback. The first report completes the case and counts the day."""
    track = the_track(track_key)
    attempt = find_attempt(db, auth.owner_id, track.key, attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Attempt not found")
    now = now_utc()
    acknowledge(attempt, zone, now)
    db.commit()
    summary = progress(db, auth.owner_id, track, zone, now, attempt.case_key)
    return {"progress": progress_payload(track, summary)}
