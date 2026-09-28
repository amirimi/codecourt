from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import BrowserSession, get_db


HOME_PATH = "/"


def browser_session(request: Request, db: Annotated[Session, Depends(get_db)]) -> str:
    session_id = request.state.session_id
    now = datetime.now(timezone.utc)
    statement = insert(BrowserSession).values(
        id=session_id,
        created_at=now,
        last_seen_at=now,
        direct_dependencies=[],
        matched_packages=[],
        manifest_prompt_dismissed=False,
        resume_path=HOME_PATH,
        shortcut_hint_seen=False,
    )
    db.execute(
        statement.on_conflict_do_update(
            index_elements=[BrowserSession.id],
            set_={"last_seen_at": now},
        )
    )
    db.commit()
    return session_id


Identity = Annotated[str, Depends(browser_session)]
Database = Annotated[Session, Depends(get_db)]
