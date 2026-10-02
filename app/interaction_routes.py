from __future__ import annotations

from fastapi import APIRouter, Response

from app.identity import Database, OwnerId, now_utc
from app.interactions import PageStep, record


router = APIRouter(prefix="/api")


@router.post("/interactions", status_code=204)
def record_step(step: PageStep, db: Database, owner_id: OwnerId) -> Response:
    """Keep one step the page saw. Past the per-owner cap the step is dropped and the page is not told."""
    record(db, owner_id, step.kind, step.subject, dict(step.detail), now_utc())
    db.commit()
    return Response(status_code=204)
