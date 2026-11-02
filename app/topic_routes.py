"""Topic routes for a signed-in account: read the list it may choose from, and save its choice. Guests are refused."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.account_topics import save_tags, topics_payload
from app.auth import signed_in_only
from app.db import Account
from app.identity import CurrentAuth, Database, now_utc
from app.topics import CANDIDATE_CAP, is_canonical, tag_table


router = APIRouter(prefix="/api")

TopicKey = Annotated[str, Field(max_length=50)]


class TopicsBody(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    topics: list[TopicKey] = Field(max_length=CANDIDATE_CAP)


def signed_in_account(db: Database, auth: CurrentAuth) -> Account:
    signed_in_only(auth)
    account = db.get(Account, auth.account_id)
    assert account is not None, "A signed-in credential names an existing account."
    return account


@router.get("/account/topics")
def read_topics(db: Database, auth: CurrentAuth) -> dict[str, object]:
    return topics_payload(db, signed_in_account(db, auth))


@router.put("/account/topics")
def choose_topics(body: TopicsBody, db: Database, auth: CurrentAuth) -> dict[str, object]:
    """Replace the account's topics and finish its onboarding. The same body twice leaves the same state."""
    account = signed_in_account(db, auth)
    table = tag_table()
    malformed = [key for key in body.topics if not is_canonical(table, key)]
    if malformed:
        raise HTTPException(status_code=422, detail=f"{malformed[0]!r} is not a topic tag.")
    save_tags(db, account.id, frozenset(body.topics), now_utc())
    return topics_payload(db, account)
