"""Accounts, and moving a guest's work into one.

A sign-in runs as one transaction. It locks the account row, then its owner row, then the guest owner row, so
repeated callbacks and competing tabs claim a guest at most once and never for two accounts. A first sign-in
turns the guest owner itself into the account owner. A later one merges the guest into the account's owner by
filling only what the account lacks, then deletes the guest. Investigations move whole and their events are never
rewritten. Every claim revokes the guest's credentials, and every sign-in issues a new credential.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.capacity import fits_together, usage_of
from app.db import (
    Account,
    Carry,
    InteractionRecord,
    Investigation,
    InvestigationEvent,
    Item,
    Judgment,
    Owner,
    TrackAttempt,
)
from app.identity import HOME_PATH, Auth, issue, new_owner, owner_reference, revoke_owner
from app.interactions import record


SignInMethod = Literal["redirect", "one_tap"]
ClaimMode = Literal["none", "declined", "attached", "merged", "already_claimed", "claimed_elsewhere", "over_limit"]


MAX_PICTURE_URL = 2_048


@dataclass(frozen=True)
class ProviderIdentity:
    issuer: str
    subject: str
    email: str | None
    name: str | None
    picture: str | None


@dataclass(frozen=True)
class Work:
    practice_calls: int
    investigations: int
    kept_checks: int

    @property
    def empty(self) -> bool:
        return self.practice_calls == 0 and self.investigations == 0 and self.kept_checks == 0


@dataclass(frozen=True)
class Claim:
    mode: ClaimMode
    moved: Work | None = None
    dropped_practice_calls: int = 0
    dropped_carries: int = 0
    guest_owner_ref: str | None = None


@dataclass(frozen=True)
class SignedIn:
    auth: Auth
    claim: Claim
    email: str | None


def work_of(db: Session, owner_id: str) -> Work:
    practice = db.scalar(select(func.count()).select_from(Judgment).where(Judgment.owner_id == owner_id))
    started = db.scalar(
        select(func.count(func.distinct(InvestigationEvent.investigation_id)))
        .join(Investigation, Investigation.id == InvestigationEvent.investigation_id)
        .where(Investigation.owner_id == owner_id)
    )
    kept = db.scalar(
        select(func.count())
        .select_from(InvestigationEvent)
        .join(Investigation, Investigation.id == InvestigationEvent.investigation_id)
        .where(Investigation.owner_id == owner_id, InvestigationEvent.kind == "kept")
    )
    return Work(practice_calls=practice or 0, investigations=started or 0, kept_checks=kept or 0)


def picture_url(claim: object) -> str | None:
    """The provider's profile photo address, kept only as a plain absolute https URL of bounded length."""
    if not isinstance(claim, str) or len(claim) > MAX_PICTURE_URL:
        return None
    parts = urlsplit(claim)
    if parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.password is not None:
        return None
    return claim


def lock_account(db: Session, identity: ProviderIdentity, now: datetime) -> Account:
    db.execute(
        insert(Account)
        .values(
            id=str(uuid4()),
            issuer=identity.issuer,
            subject=identity.subject,
            email=identity.email,
            name=identity.name,
            picture_url=identity.picture,
            created_at=now,
            last_sign_in_at=now,
        )
        .on_conflict_do_update(
            constraint="one_account_per_identity",
            set_={
                "email": identity.email,
                "name": identity.name,
                "picture_url": identity.picture,
                "last_sign_in_at": now,
            },
        )
    )
    account = db.scalar(
        select(Account)
        .where(Account.issuer == identity.issuer, Account.subject == identity.subject)
        .with_for_update()
    )
    assert account is not None, "The account row exists after its upsert."
    return account


def merge_into(db: Session, source: Owner, target: Owner) -> Claim:
    """Fill the target with the source's work where the target has none, then delete the source."""
    moved = work_of(db, source.id)
    db.execute(update(Investigation).where(Investigation.owner_id == source.id).values(owner_id=target.id))
    db.execute(update(InteractionRecord).where(InteractionRecord.owner_id == source.id).values(owner_id=target.id))
    judged = select(Judgment.item_id).where(Judgment.owner_id == target.id)
    db.execute(
        update(Judgment)
        .where(Judgment.owner_id == source.id, Judgment.item_id.not_in(judged))
        .values(owner_id=target.id)
    )
    carried = select(Carry.motif_key).where(Carry.owner_id == target.id)
    db.execute(
        update(Carry)
        .where(Carry.owner_id == source.id, Carry.motif_key.not_in(carried))
        .values(owner_id=target.id)
    )
    dropped_calls = db.scalar(select(func.count()).select_from(Judgment).where(Judgment.owner_id == source.id)) or 0
    dropped_carries = db.scalar(select(func.count()).select_from(Carry).where(Carry.owner_id == source.id)) or 0
    if not target.direct_dependencies and source.direct_dependencies:
        target.direct_dependencies = list(source.direct_dependencies)
        target.matched_packages = list(source.matched_packages)
    target.manifest_prompt_dismissed = target.manifest_prompt_dismissed or source.manifest_prompt_dismissed
    target.shortcut_hint_seen = target.shortcut_hint_seen or source.shortcut_hint_seen
    if target.resume_path == HOME_PATH:
        target.resume_path = source.resume_path
    db.flush()
    db.execute(delete(Owner).where(Owner.id == source.id))
    return Claim(
        mode="merged",
        moved=Work(
            practice_calls=moved.practice_calls - dropped_calls,
            investigations=moved.investigations,
            kept_checks=moved.kept_checks,
        ),
        dropped_practice_calls=dropped_calls,
        dropped_carries=dropped_carries,
        guest_owner_ref=owner_reference(source.id),
    )


def claim_guest(
    db: Session,
    account: Account,
    owner: Owner | None,
    guest: Auth,
    now: datetime,
) -> tuple[Owner | None, Claim]:
    source = db.scalar(select(Owner).where(Owner.id == guest.owner_id).with_for_update())
    if source is None or source.cohort is not None:
        return owner, Claim(mode="claimed_elsewhere")
    if source.account_id == account.id:
        return owner, Claim(mode="already_claimed")
    if source.account_id is not None:
        return owner, Claim(mode="claimed_elsewhere")
    if owner is None:
        work = work_of(db, source.id)
        source.account_id = account.id
        revoke_owner(db, source.id, "guest", now)
        return source, Claim(mode="attached", moved=work, guest_owner_ref=owner_reference(source.id))
    if not fits_together(usage_of(db, source.id), usage_of(db, owner.id)):
        return owner, Claim(mode="over_limit")
    return owner, merge_into(db, source, owner)


def sign_in(
    db: Session, identity: ProviderIdentity, guest: Auth | None, keep: bool, method: SignInMethod, now: datetime
) -> SignedIn:
    account = lock_account(db, identity, now)
    owner = db.scalar(select(Owner).where(Owner.account_id == account.id).with_for_update())
    claim = Claim(mode="none")
    if guest is not None and keep:
        owner, claim = claim_guest(db, account, owner, guest, now)
    elif guest is not None:
        claim = Claim(mode="declined")
    if owner is None:
        owner = new_owner(str(uuid4()), account.id, now)
        db.add(owner)
        db.flush()
    auth = issue(db, owner.id, account.id, now)
    record(db, owner.id, "sign_in_completed", None, {"method": method, "claim": claim.mode}, now)
    db.commit()
    return SignedIn(auth=auth, claim=claim, email=account.email)


def delete_activity(db: Session, auth: Auth) -> None:
    """Delete the owner and, for an account, the account. Cascades remove its records and every credential."""
    if auth.account_id is not None:
        db.execute(delete(Account).where(Account.id == auth.account_id))
    else:
        db.execute(delete(Owner).where(Owner.id == auth.owner_id))
    db.commit()


def iso(moment: date | datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.isoformat()


def export_activity(db: Session, auth: Auth, now: datetime) -> dict[str, object]:
    """Everything saved for this owner, in the form each table holds it. Drafts live only in the browser."""
    owner = db.get(Owner, auth.owner_id)
    assert owner is not None, "An authenticated owner exists."
    account = None
    if owner.account is not None:
        account = {
            "email": owner.account.email,
            "name": owner.account.name,
            "picture_url": owner.account.picture_url,
            "created_at": iso(owner.account.created_at),
        }
    practice = [
        {
            "item": item.slug,
            "title": item.title,
            "decision": judgment.decision,
            "reason": judgment.reason,
            "confidence": judgment.confidence,
            "findings_read": judgment.findings_read,
            "time_to_judgment_ms": judgment.time_to_judgment_ms,
            "opened_contexts": judgment.opened_contexts,
            "selected_lines": judgment.selected_lines,
            "created_at": iso(judgment.created_at),
        }
        for judgment, item in db.execute(
            select(Judgment, Item)
            .join(Item, Item.id == Judgment.item_id)
            .where(Judgment.owner_id == owner.id)
            .order_by(Judgment.created_at)
        ).tuples()
    ]
    carries = [
        {"motif": carry.motif_key, "item": item.slug, "outcome": carry.outcome, "created_at": iso(carry.created_at)}
        for carry, item in db.execute(
            select(Carry, Item).join(Item, Item.id == Carry.item_id).where(Carry.owner_id == owner.id)
        ).tuples()
    ]
    investigations = []
    for investigation in db.scalars(
        select(Investigation).where(Investigation.owner_id == owner.id).order_by(Investigation.created_at)
    ):
        events = db.scalars(
            select(InvestigationEvent)
            .where(InvestigationEvent.investigation_id == investigation.id)
            .order_by(InvestigationEvent.seq)
        )
        investigations.append(
            {
                "id": investigation.id,
                "case": investigation.case_key,
                "created_at": iso(investigation.created_at),
                "events": [
                    {
                        "id": event.id,
                        "seq": event.seq,
                        "kind": event.kind,
                        "payload": event.payload,
                        "created_at": iso(event.created_at),
                    }
                    for event in events
                ],
            }
        )
    return {
        "exported_at": now.isoformat(),
        "owner": {"kind": auth.kind, "account": account, "created_at": iso(owner.created_at)},
        "preferences": {
            "direct_dependencies": owner.direct_dependencies,
            "matched_packages": owner.matched_packages,
            "manifest_prompt_dismissed": owner.manifest_prompt_dismissed,
            "shortcut_hint_seen": owner.shortcut_hint_seen,
            "resume_path": owner.resume_path,
        },
        "practice": practice,
        "carries": carries,
        "investigations": investigations,
        "tracks": [
            {
                "track": attempt.track_key,
                "case": attempt.case_key,
                "number": attempt.number,
                "answer": attempt.answer_key,
                "correct": attempt.correct,
                "hint_open": attempt.hint_open,
                "opened_views": attempt.opened_views,
                "elapsed_ms": attempt.elapsed_ms,
                "created_at": iso(attempt.created_at),
                "seen_at": iso(attempt.seen_at),
                "local_date": iso(attempt.local_date),
                "timezone": attempt.timezone,
            }
            for attempt in db.scalars(
                select(TrackAttempt)
                .where(TrackAttempt.owner_id == owner.id)
                .order_by(TrackAttempt.created_at, TrackAttempt.number)
            )
        ],
        "interactions": [
            {"kind": entry.kind, "subject": entry.subject, "detail": entry.detail, "created_at": iso(entry.created_at)}
            for entry in db.scalars(
                select(InteractionRecord)
                .where(InteractionRecord.owner_id == owner.id)
                .order_by(InteractionRecord.created_at, InteractionRecord.id)
            )
        ],
        "not_included": "Unsaved drafts stay in the browser that wrote them and are never sent to the server.",
    }
