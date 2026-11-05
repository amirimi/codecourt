"""The tags an account saved, the list it is offered to choose from, a topic it types, and the end of its onboarding.

Saving replaces the whole set under a lock on the account row and marks onboarding finished the first time, so the
same set sent twice leaves the same state. Before onboarding ends, the strongest tags from the GitHub snapshot start
selected. Afterwards the saved set is selected and stays in the list. Only the account's owner reads its tags.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.accounts import github_identity
from app.db import Account, AccountTag, Item, Owner
from app.dependency_reader import reading_pending
from app.identity import now_utc
from app.practice import tracks
from app.suggestions import Profile, profile_of
from app.topic_counts import counted_tags, stored_counts
from app.topics import SAVE_CAP, RepositorySignals, candidates, keep_chosen, label, repository_signals, tag_points, tag_table
from app.typed_topics import Refused, Resolved, known_tags, resolve


def chosen_tags(db: Session, account_id: str) -> frozenset[str]:
    return frozenset(db.scalars(select(AccountTag.tag).where(AccountTag.account_id == account_id)))


def owner_tags(db: Session, owner_id: str) -> frozenset[str]:
    """The saved tags of the account an owner belongs to. A guest has none."""
    return frozenset(
        db.scalars(select(AccountTag.tag).join(Owner, Owner.account_id == AccountTag.account_id).where(Owner.id == owner_id))
    )


def found_tags(db: Session, account_id: str) -> frozenset[str]:
    """The tags the account's GitHub snapshot holds from repositories pushed within the window."""
    identity = github_identity(db, account_id)
    if identity is None or identity.snapshot is None:
        return frozenset()
    signals = repository_signals(identity.snapshot.repositories)
    return frozenset(tag_points(tag_table(), signals, now_utc()).points)


def owner_profile(db: Session, owner_id: str) -> Profile:
    """What suggestions read for an owner, their saved tags and the tags of their GitHub. A guest has neither."""
    account_id = db.scalar(select(Owner.account_id).where(Owner.id == owner_id))
    if account_id is None:
        return {}
    return profile_of(chosen_tags(db, account_id), found_tags(db, account_id))


def catalog_tags(db: Session) -> list[tuple[str, ...]]:
    """The tags of every track and practice item, so a person can choose any tag a challenge matches."""
    item_tags = [tuple(tags) for tags in db.scalars(select(Item.tags))]
    return [*(track.topics for track in tracks()), *item_tags]


def tag_labels(tags: frozenset[str]) -> list[dict[str, str]]:
    table = tag_table()
    return [{"key": tag, "label": label(table, tag)} for tag in sorted(tags)]


def save_tags(db: Session, account_id: str, tags: frozenset[str], now: datetime) -> None:
    """Replace the account's tags with `tags` and finish its onboarding if it has not finished."""
    account = db.get(Account, account_id, with_for_update=True)
    assert account is not None, "A signed-in credential names an existing account."
    db.execute(delete(AccountTag).where(AccountTag.account_id == account_id))
    db.add_all(AccountTag(account_id=account_id, tag=tag) for tag in tags)
    if account.onboarded_at is None:
        account.onboarded_at = now
    db.commit()


def topics_payload(db: Session, account: Account) -> dict[str, object]:
    """The list the wizard and Settings show, what starts selected, how many can be saved, and where the list came from.

    The list and `dependencies_pending` come from one read of the snapshot. The background read writes the names and
    marks the snapshot read in one commit, so a page told the read has finished always holds what it found.
    """
    table = tag_table()
    identity = github_identity(db, account.id)
    signals: tuple[RepositorySignals, ...] = ()
    pending = False
    if identity is not None and identity.snapshot is not None:
        signals = repository_signals(identity.snapshot.repositories)
        pending = reading_pending(identity.snapshot.fetched_at, identity.snapshot.dependencies_read_at, now_utc())
    points = tag_points(table, signals, now_utc())
    offer = candidates(table, points, catalog_tags(db), stored_counts(db, frozenset(points.points)))
    listed = offer.topics
    selected = list(offer.preselected)
    if account.onboarded_at is not None:
        chosen = chosen_tags(db, account.id)
        listed = keep_chosen(table, offer, chosen)
        selected = sorted(chosen)
    return {
        "topics": [{"key": entry.tag, "label": entry.label, "group": entry.group} for entry in listed],
        "selected": selected,
        "save_cap": SAVE_CAP,
        "source": offer.source,
        "github_connected": identity is not None,
        "dependencies_pending": pending,
    }


def typed_topic(db: Session, text: str) -> Resolved | Refused:
    table = tag_table()
    return resolve(table, known_tags(table, counted_tags(db)), text)
