"""The topics an account chose, the list it is offered to choose from, and the end of its onboarding.

Saving replaces the whole set under a lock on the account row and marks onboarding finished the first time, so the
same set sent twice leaves the same state. Before onboarding ends, the strongest matches from the GitHub snapshot
start selected. Afterwards the saved set is selected and stays in the list. Only the account's owner reads its topics.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.accounts import github_identity
from app.db import Account, AccountTopic, Owner
from app.topics import RepositorySignals, Vocabulary, candidates, keep_chosen, repository_signals, vocabulary


def chosen_topics(db: Session, account_id: str) -> frozenset[str]:
    return frozenset(db.scalars(select(AccountTopic.topic_key).where(AccountTopic.account_id == account_id)))


def owner_topics(db: Session, owner_id: str) -> frozenset[str]:
    """The chosen topics of the account an owner belongs to. A guest has none."""
    return frozenset(
        db.scalars(
            select(AccountTopic.topic_key)
            .join(Owner, Owner.account_id == AccountTopic.account_id)
            .where(Owner.id == owner_id)
        )
    )


def snapshot_signals(db: Session, account_id: str) -> tuple[RepositorySignals, ...] | None:
    identity = github_identity(db, account_id)
    if identity is None or identity.snapshot is None:
        return None
    return repository_signals(identity.snapshot.repositories)


def in_vocabulary_order(topics: Vocabulary, keys: frozenset[str]) -> list[str]:
    return sorted(keys, key=topics.position)


def topic_labels(keys: frozenset[str]) -> list[dict[str, str]]:
    topics = vocabulary()
    return [{"key": key, "label": topics.topic(key).label} for key in in_vocabulary_order(topics, keys)]


def save_topics(db: Session, account_id: str, keys: frozenset[str], now: datetime) -> None:
    """Replace the account's topics with `keys` and finish its onboarding if it has not finished."""
    topics = vocabulary()
    assert all(topics.has(key) for key in keys), "Only vocabulary topics are saved."
    account = db.get(Account, account_id, with_for_update=True)
    assert account is not None, "A signed-in credential names an existing account."
    db.execute(delete(AccountTopic).where(AccountTopic.account_id == account_id))
    db.add_all(AccountTopic(account_id=account_id, topic_key=key) for key in keys)
    if account.onboarded_at is None:
        account.onboarded_at = now
    db.commit()


def topics_payload(db: Session, account: Account) -> dict[str, object]:
    """The list the wizard and Settings show, what starts selected, and where the list came from."""
    topics = vocabulary()
    offer = candidates(topics, snapshot_signals(db, account.id), account.id)
    listed = offer.topics
    selected = list(offer.preselected)
    if account.onboarded_at is not None:
        chosen = chosen_topics(db, account.id)
        listed = keep_chosen(topics, offer, chosen)
        selected = in_vocabulary_order(topics, chosen)
    return {
        "topics": [{"key": entry.topic.key, "label": entry.topic.label, "group": entry.group} for entry in listed],
        "selected": selected,
        "source": offer.source,
        "github_connected": github_identity(db, account.id) is not None,
    }
