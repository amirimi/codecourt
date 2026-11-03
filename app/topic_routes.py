"""Topic routes for a signed-in account: read the list it may choose from, and save its choice. Guests are refused."""

from __future__ import annotations

from typing import Annotated, assert_never

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.account_topics import save_tags, topics_payload, typed_topic
from app.auth import signed_in_only
from app.db import Account
from app.identity import CurrentAuth, Database, now_utc
from app.topics import SAVE_CAP, Refused, is_canonical, label, tag_table
from app.typed_topics import Resolved


router = APIRouter(prefix="/api")

TopicKey = Annotated[str, Field(max_length=50)]


class TopicsBody(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    topics: list[TopicKey] = Field(max_length=SAVE_CAP)


class TypedTopic(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str = Field(max_length=100)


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


def refusal(refused: Refused, text: str) -> str:
    match refused.reason:
        case "format":
            return "Use letters, digits and hyphens, such as machine-learning."
        case "stop_word":
            return f"{text.strip()} names no technology to practise."
        case unknown:
            assert_never(unknown)


@router.post("/account/topics/resolve")
def resolve_topic(body: TypedTopic, db: Database, auth: CurrentAuth) -> dict[str, object]:
    """The topic tag typed text stands for, with the known tag a typo most likely meant. Nothing is saved."""
    signed_in_account(db, auth)
    table = tag_table()
    match typed_topic(db, body.text):
        case Refused() as refused:
            raise HTTPException(status_code=422, detail=refusal(refused, body.text))
        case Resolved(tag=tag, suggestion=suggestion):
            offered = None
            if suggestion is not None:
                offered = {"key": suggestion, "label": label(table, suggestion)}
            return {"key": tag, "label": label(table, tag), "suggestion": offered}
        case unknown:
            assert_never(unknown)
