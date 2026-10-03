"""The rules for track progress, applied in one place so every route counts the same way.

A submission becomes a numbered attempt, idempotent on the page's id for it. Seeing the feedback stamps the attempt
once with the learner's local date, and that is what completes a case and counts a streak day. Completion is
distinct cases with a seen attempt, so a retry adds an attempt and never a completion. The track result reads only
first attempts.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import TrackAttempt
from app.tracks import Track, TrackAnswer, TrackCase


MAX_ATTEMPTS_PER_CASE = 20
UTC = ZoneInfo("UTC")


class AttemptConflict(RuntimeError):
    """The page reused one submission id for a different case."""


@dataclass(frozen=True)
class Submission:
    client_id: str
    answer: TrackAnswer
    hint_open: bool
    opened_views: tuple[str, ...]
    elapsed_ms: int


@dataclass(frozen=True)
class Unsaved:
    """A result past the attempt cap: shown to the learner and stored nowhere."""

    case_key: str
    answer_key: str
    correct: bool


@dataclass(frozen=True)
class Progress:
    total: int
    completed: frozenset[str]
    first_try_correct: int
    streak: int
    next_case: TrackCase | None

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


def next_case(track: Track, completed: frozenset[str], current: str | None) -> TrackCase | None:
    """The first incomplete case after the current one, then the first incomplete case from the start."""
    remaining = [case for case in track.cases if case.key not in completed]
    position = 0
    if current is not None:
        found = track.case(current)
        assert found is not None, "The current case belongs to this track."
        position = found.position
    later = [case for case in remaining if case.position > position]
    if later:
        return later[0]
    if remaining:
        return remaining[0]
    return None


def lock_case(db: Session, owner_id: str, case_key: str) -> None:
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"track:{owner_id}:{case_key}"))))


def by_client_id(db: Session, owner_id: str, client_id: str) -> TrackAttempt | None:
    return db.scalar(select(TrackAttempt).where(TrackAttempt.owner_id == owner_id, TrackAttempt.client_id == client_id))


def submit(db: Session, owner_id: str, track: Track, case: TrackCase, submission: Submission, now: datetime) -> TrackAttempt | Unsaved:
    """Record one attempt, or return the one this submission already made. The caller commits."""
    lock_case(db, owner_id, case.key)
    existing = by_client_id(db, owner_id, submission.client_id)
    if existing is not None:
        if existing.case_key != case.key:
            raise AttemptConflict(submission.client_id)
        return existing
    held = db.scalar(
        select(func.count())
        .select_from(TrackAttempt)
        .where(TrackAttempt.owner_id == owner_id, TrackAttempt.case_key == case.key)
    ) or 0
    if held >= MAX_ATTEMPTS_PER_CASE:
        return Unsaved(case_key=case.key, answer_key=submission.answer.key, correct=submission.answer.correct)
    attempt = TrackAttempt(
        id=str(uuid4()),
        owner_id=owner_id,
        client_id=submission.client_id,
        track_key=track.key,
        case_key=case.key,
        number=held + 1,
        answer_key=submission.answer.key,
        correct=submission.answer.correct,
        hint_open=submission.hint_open,
        opened_views=list(submission.opened_views),
        elapsed_ms=submission.elapsed_ms,
        created_at=now,
    )
    db.add(attempt)
    db.flush()
    return attempt


def find_attempt(db: Session, owner_id: str, track_key: str, attempt_id: str) -> TrackAttempt | None:
    return db.scalar(
        select(TrackAttempt).where(
            TrackAttempt.id == attempt_id,
            TrackAttempt.owner_id == owner_id,
            TrackAttempt.track_key == track_key,
        )
    )


def acknowledge(attempt: TrackAttempt, zone: ZoneInfo, now: datetime) -> None:
    """Stamp the moment the feedback was shown. Only the first acknowledgement counts. The caller commits."""
    if attempt.seen_at is not None:
        return
    attempt.seen_at = now
    attempt.local_date = local_date(now, zone)
    attempt.timezone = zone.key


def latest_attempt(db: Session, owner_id: str, case_key: str) -> TrackAttempt | None:
    return db.scalar(
        select(TrackAttempt)
        .where(TrackAttempt.owner_id == owner_id, TrackAttempt.case_key == case_key)
        .order_by(TrackAttempt.number.desc())
        .limit(1)
    )


def active_days(db: Session, owner_id: str) -> set[date]:
    days = db.scalars(
        select(TrackAttempt.local_date)
        .where(TrackAttempt.owner_id == owner_id, TrackAttempt.local_date.is_not(None))
        .distinct()
    )
    return {day for day in days if day is not None}


def progress(db: Session, owner_id: str, track: Track, zone: ZoneInfo, now: datetime, current: str | None) -> Progress:
    attempts = list(
        db.scalars(select(TrackAttempt).where(TrackAttempt.owner_id == owner_id, TrackAttempt.track_key == track.key))
    )
    completed = frozenset(attempt.case_key for attempt in attempts if attempt.seen_at is not None)
    return Progress(
        total=len(track.cases),
        completed=completed,
        first_try_correct=sum(attempt.number == 1 and attempt.correct for attempt in attempts),
        streak=streak_length(active_days(db, owner_id), local_date(now, zone)),
        next_case=next_case(track, completed, current),
    )
