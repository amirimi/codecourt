"""How much investigation data one owner may accumulate.

Every investigation page replays its whole event log, and Home, History, Investigate, Patterns and Settings replay
every investigation the owner has. These caps bound that work. Real use stays far below them: an investigation
records 10 to 40 events, and an owner keeps a handful of investigations. Caps refuse new writes only, so data
already stored stays readable.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import Investigation, InvestigationEvent


MAX_EVENTS_PER_INVESTIGATION = 250
MAX_EVENTS_PER_OWNER = 750
MAX_INVESTIGATIONS_PER_OWNER = 30


class CapacityReached(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Usage:
    investigations: int
    events: int


def usage_of(db: Session, owner_id: str) -> Usage:
    investigations = db.scalar(select(func.count()).select_from(Investigation).where(Investigation.owner_id == owner_id))
    events = db.scalar(
        select(func.count())
        .select_from(InvestigationEvent)
        .join(Investigation, Investigation.id == InvestigationEvent.investigation_id)
        .where(Investigation.owner_id == owner_id)
    )
    return Usage(investigations=investigations or 0, events=events or 0)


def refuse_event(investigation_events: int, usage: Usage) -> None:
    """Refuse one more event when this investigation or the owner already holds as many as LiCode keeps."""
    if investigation_events >= MAX_EVENTS_PER_INVESTIGATION:
        raise CapacityReached(
            f"This investigation holds {MAX_EVENTS_PER_INVESTIGATION} recorded steps, the most LiCode keeps in one, "
            "so nothing was recorded. Start over to continue in a new investigation."
        )
    if usage.events >= MAX_EVENTS_PER_OWNER:
        raise CapacityReached(
            f"You have {MAX_EVENTS_PER_OWNER} recorded steps across your investigations, the most LiCode keeps per "
            "person, so nothing was recorded. Deleting your activity in Settings clears them."
        )


def refuse_investigation(usage: Usage) -> None:
    if usage.investigations >= MAX_INVESTIGATIONS_PER_OWNER:
        raise CapacityReached(
            f"You have {MAX_INVESTIGATIONS_PER_OWNER} investigations, the most LiCode keeps per person, so no new one "
            "was started. Earlier investigations stay in History."
        )


def fits_together(first: Usage, second: Usage) -> bool:
    """Whether two owners' work would stay within the owner caps if merged into one."""
    return (
        first.investigations + second.investigations <= MAX_INVESTIGATIONS_PER_OWNER
        and first.events + second.events <= MAX_EVENTS_PER_OWNER
    )
