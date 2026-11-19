"""The rules for case calls and journey progress, applied in one place so every route counts the same way.

A learner keeps one call per case, idempotent on the page's id for it, and a second call on the same case is refused.
Seeing Unwind stamps the call once with the learner's local date, and that is what completes a case and counts a
streak day. Calls are ungraded, so a journey reports completion and never a score.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db import CaseAttempt
from app.practice import Case, Direction, Journey, find_case


UTC = ZoneInfo("UTC")
TWO_HOURS_MS = 7_200_000
OVER_TWO_HOURS_MS = TWO_HOURS_MS + 1


def recorded_wait(elapsed_ms: int) -> int:
    """A learner may take as long as they like. A wait past two hours is stored as one fixed value, so it reads as
    "over two hours", still sorts after every shorter wait, and always fits the column."""
    if elapsed_ms > TWO_HOURS_MS:
        return OVER_TWO_HOURS_MS
    return elapsed_ms


class AttemptConflict(RuntimeError):
    """The page reused one submission id for a different case."""


class CallAlreadyKept(RuntimeError):
    """The learner already kept a call on this case, and a case takes one."""


@dataclass(frozen=True)
class Submission:
    client_id: str
    direction: Direction
    note: str | None
    opened_views: tuple[str, ...]
    elapsed_ms: int


@dataclass(frozen=True)
class Progress:
    total: int
    completed: frozenset[str]
    streak: int
    next_case: Case | None

    @property
    def finished(self) -> bool:
        return len(self.completed) == self.total


def parse_zone(name: str | None) -> ZoneInfo:
    """The learner's IANA timezone as the browser reports it, or UTC for anything the zone database does not hold."""
    if not name:
        return UTC
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return UTC


def local_date(moment: datetime, zone: ZoneInfo) -> date:
    return moment.astimezone(zone).date()


def streak_length(days: set[date], today: date) -> int:
    """Consecutive active days ending today, or ending yesterday while today is still open."""
    cursor = today
    if cursor not in days:
        cursor = today - timedelta(days=1)
    length = 0
    while cursor in days:
        length += 1
        cursor -= timedelta(days=1)
    return length


def next_case(journey: Journey, completed: frozenset[str], current: str | None) -> Case | None:
    """The first incomplete case after the current one, then the first incomplete case from the start."""
    remaining = [case for case in journey.cases if case.key not in completed]
    position = 0
    if current is not None:
        position = journey.position(current)
    later = [case for case in remaining if journey.position(case.key) > position]
    if later:
        return later[0]
    if remaining:
        return remaining[0]
    return None


def lock_case(db: Session, owner_id: str, case_key: str) -> None:
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"case:{owner_id}:{case_key}"))))


def by_client_id(db: Session, owner_id: str, client_id: str) -> CaseAttempt | None:
    return db.scalar(select(CaseAttempt).where(CaseAttempt.owner_id == owner_id, CaseAttempt.client_id == client_id))


def submit(db: Session, owner_id: str, case: Case, submission: Submission, now: datetime) -> CaseAttempt:
    """Keep the learner's call on a case, or return the one this submission already kept. The caller commits."""
    lock_case(db, owner_id, case.key)
    existing = by_client_id(db, owner_id, submission.client_id)
    if existing is not None:
        if existing.case_key != case.key:
            raise AttemptConflict(submission.client_id)
        return existing
    if kept_call(db, owner_id, case.key) is not None:
        raise CallAlreadyKept(case.key)
    attempt = CaseAttempt(
        id=str(uuid4()),
        owner_id=owner_id,
        client_id=submission.client_id,
        case_key=case.key,
        direction_key=submission.direction.key,
        note=submission.note,
        opened_views=list(submission.opened_views),
        elapsed_ms=submission.elapsed_ms,
        created_at=now,
    )
    db.add(attempt)
    db.flush()
    return attempt


def retired(case_key: str, direction_key: str) -> bool:
    """Whether a stored call names a case or a direction the fixtures no longer hold, because an update retired it."""
    case = find_case(case_key)
    return case is None or case.direction(direction_key) is None


def retire_stale_calls(db: Session) -> int:
    """Delete every call on a case or direction the fixtures no longer hold, with any report on it, so the learner
    calls the rewritten case afresh. Returns how many calls it deleted. The caller commits."""
    pairs = db.execute(select(CaseAttempt.case_key, CaseAttempt.direction_key).distinct()).all()
    deleted = 0
    for case_key, direction_key in pairs:
        if retired(case_key, direction_key):
            found = db.execute(delete(CaseAttempt).where(CaseAttempt.case_key == case_key, CaseAttempt.direction_key == direction_key))
            deleted += found.rowcount
    return deleted


def find_attempt(db: Session, owner_id: str, attempt_id: str) -> CaseAttempt | None:
    return db.scalar(select(CaseAttempt).where(CaseAttempt.id == attempt_id, CaseAttempt.owner_id == owner_id))


def acknowledge(attempt: CaseAttempt, zone: ZoneInfo, now: datetime) -> None:
    """Stamp the moment the feedback was shown. Only the first acknowledgement counts. The caller commits."""
    if attempt.seen_at is not None:
        return
    attempt.seen_at = now
    attempt.local_date = local_date(now, zone)
    attempt.timezone = zone.key


def kept_call(db: Session, owner_id: str, case_key: str) -> CaseAttempt | None:
    return db.scalar(select(CaseAttempt).where(CaseAttempt.owner_id == owner_id, CaseAttempt.case_key == case_key))


def active_days(db: Session, owner_id: str) -> set[date]:
    days = db.scalars(
        select(CaseAttempt.local_date)
        .where(CaseAttempt.owner_id == owner_id, CaseAttempt.local_date.is_not(None))
        .distinct()
    )
    return {day for day in days if day is not None}


def progress(db: Session, owner_id: str, journey: Journey, zone: ZoneInfo, now: datetime, current: str | None) -> Progress:
    keys = [case.key for case in journey.cases]
    attempts = list(db.scalars(select(CaseAttempt).where(CaseAttempt.owner_id == owner_id, CaseAttempt.case_key.in_(keys))))
    completed = frozenset(attempt.case_key for attempt in attempts if attempt.seen_at is not None)
    return Progress(
        total=len(journey.cases),
        completed=completed,
        streak=streak_length(active_days(db, owner_id), local_date(now, zone)),
        next_case=next_case(journey, completed, current),
    )
