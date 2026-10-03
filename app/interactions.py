"""Interaction records: the steps people take through a case, kept so LiCode can see where they stop.

Each record names its owner, guest or account, so the steps before and after registration form one trail. The page
records the steps only it sees, and the server records sign-in. Judgments and investigation steps already live in
their own tables and are not copied here. A record holds no address, user agent or free text.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import InteractionRecord


MAX_RECORDS_PER_OWNER = 2_000
MAX_DETAIL_KEYS = 8
MAX_DETAIL_VALUE = 200

PageKind = Literal[
    "visit",
    "case_opened",
    "context_opened",
    "outcome_viewed",
    "next_case",
    "carry_opened",
    "sign_in_prompted",
    "one_tap_shown",
    "one_tap_dismissed",
    "track_case_opened",
    "track_view_opened",
    "track_hint_opened",
    "track_answer_chosen",
]
ServerKind = Literal["sign_in_completed"]
Subject = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,119}$")]
DetailValue = Annotated[str, Field(max_length=MAX_DETAIL_VALUE)] | int | bool


class PageStep(BaseModel):
    """One step the page reports. Server-only kinds are not accepted here."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: PageKind
    subject: Subject | None = None
    detail: Annotated[dict[Annotated[str, Field(max_length=40)], DetailValue], Field(max_length=MAX_DETAIL_KEYS)] = {}


def record(
    db: Session,
    owner_id: str,
    kind: PageKind | ServerKind,
    subject: str | None,
    detail: dict[str, object],
    now: datetime,
) -> None:
    """Add one record unless the owner already holds the most LiCode keeps. The caller commits."""
    held = db.scalar(select(func.count()).select_from(InteractionRecord).where(InteractionRecord.owner_id == owner_id))
    if (held or 0) >= MAX_RECORDS_PER_OWNER:
        return
    db.add(
        InteractionRecord(
            id=str(uuid4()),
            owner_id=owner_id,
            kind=kind,
            subject=subject,
            detail=detail,
            created_at=now,
        )
    )
