"""Who a request acts for, resolved only from its credential.

A browser holds one opaque token in the `licode_session` cookie. The server stores its SHA-256 in
`auth_sessions`, which names the owner the token acts for and whether it is a guest or an account credential.
Private endpoints depend on `CurrentAuth` or `OwnerId`, so no handler ever takes an owner from the client.
Only `/api/me` and the sign-in routes create credentials. Cookies are written by the middleware in `app.main`
from the requests queued here, so every response type carries them.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal, assert_never
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db import AuthSession, Owner, get_db


HOME_PATH = "/"
SESSION_COOKIE = "licode_session"
PARKED_GUEST_COOKIE = "licode_guest"
AUTH_COOKIE_PATH = "/api/auth"
GUEST_IDLE = timedelta(days=365)
ACCOUNT_IDLE = timedelta(days=14)
ACCOUNT_LIFETIME = timedelta(days=30)
TOUCH_INTERVAL = timedelta(minutes=5)
Kind = Literal["guest", "account"]


@dataclass(frozen=True)
class Auth:
    credential_id: str
    owner_id: str
    kind: Kind
    account_id: str | None
    token: str

    @property
    def owner_ref(self) -> str:
        return owner_reference(self.owner_id)

    @property
    def csrf_token(self) -> str:
        return csrf_token(self.token)


@dataclass(frozen=True)
class Ended:
    """A credential that was valid once and is now expired, revoked, or no longer matches its owner."""

    kind: Kind


@dataclass(frozen=True)
class CookieWrite:
    name: str
    value: str | None
    max_age: int
    path: str


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """SHA-256 of a token. A legacy UUID cookie is canonicalised first, as the release that issued it stored it."""
    try:
        candidate = str(UUID(token))
    except ValueError:
        candidate = token
    return hashlib.sha256(candidate.encode()).hexdigest()


def owner_reference(owner_id: str) -> str:
    """A one-way reference the browser can hold. A legacy owner id is also that owner's credential, so it never leaves."""
    return hashlib.sha256(f"licode-owner:{owner_id}".encode()).hexdigest()[:32]


def csrf_token(token: str) -> str:
    return hashlib.sha256(f"licode-csrf:{token}".encode()).hexdigest()


def parse_kind(value: str) -> Kind:
    match value:
        case "guest":
            return "guest"
        case "account":
            return "account"
        case _:
            raise AssertionError(f"auth_sessions.kind holds an unknown value: {value}")


def idle_window(kind: Kind) -> timedelta:
    match kind:
        case "guest":
            return GUEST_IDLE
        case "account":
            return ACCOUNT_IDLE
        case _:
            assert_never(kind)


def live(session: AuthSession, owner: Owner, kind: Kind, now: datetime) -> bool:
    if session.revoked_at is not None or session.idle_expires_at <= now:
        return False
    if session.absolute_expires_at is not None and session.absolute_expires_at <= now:
        return False
    if owner.cohort is not None:
        return False
    match kind:
        case "guest":
            return owner.account_id is None
        case "account":
            return owner.account_id is not None
        case _:
            assert_never(kind)


def touch(db: Session, session: AuthSession, owner: Owner, kind: Kind, now: datetime) -> None:
    if now - session.last_seen_at < TOUCH_INTERVAL:
        return
    session.last_seen_at = now
    session.idle_expires_at = now + idle_window(kind)
    owner.last_seen_at = now
    db.commit()


def authenticate(db: Session, token: str, now: datetime) -> Auth | Ended | None:
    row = (
        db.execute(
            select(AuthSession, Owner)
            .join(Owner, AuthSession.owner_id == Owner.id)
            .where(AuthSession.token_hash == token_hash(token))
        )
        .tuples()
        .first()
    )
    if row is None:
        return None
    session, owner = row
    kind = parse_kind(session.kind)
    if not live(session, owner, kind, now):
        return Ended(kind)
    touch(db, session, owner, kind, now)
    return Auth(credential_id=session.id, owner_id=owner.id, kind=kind, account_id=owner.account_id, token=token)


def issue(db: Session, owner_id: str, account_id: str | None, now: datetime) -> Auth:
    """Add a fresh credential for an owner. The caller commits, so issuing joins the caller's transaction."""
    kind: Kind = "guest"
    lifetime: datetime | None = None
    if account_id is not None:
        kind = "account"
        lifetime = now + ACCOUNT_LIFETIME
    token = new_token()
    session = AuthSession(
        id=str(uuid4()),
        token_hash=token_hash(token),
        owner_id=owner_id,
        kind=kind,
        created_at=now,
        last_seen_at=now,
        idle_expires_at=now + idle_window(kind),
        absolute_expires_at=lifetime,
        revoked_at=None,
    )
    db.add(session)
    return Auth(credential_id=session.id, owner_id=owner_id, kind=kind, account_id=account_id, token=token)


def new_owner(owner_id: str, account_id: str | None, now: datetime) -> Owner:
    return Owner(
        id=owner_id,
        created_at=now,
        last_seen_at=now,
        direct_dependencies=[],
        matched_packages=[],
        manifest_prompt_dismissed=False,
        resume_path=HOME_PATH,
        shortcut_hint_seen=False,
        cohort=None,
        account_id=account_id,
    )


def start_guest(db: Session, now: datetime) -> Auth:
    owner = new_owner(str(uuid4()), None, now)
    db.add(owner)
    db.flush()
    auth = issue(db, owner.id, None, now)
    db.commit()
    return auth


def revoke(db: Session, credential_id: str, now: datetime) -> None:
    db.execute(
        update(AuthSession)
        .where(AuthSession.id == credential_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def revoke_owner(db: Session, owner_id: str, kind: Kind, now: datetime) -> None:
    db.execute(
        update(AuthSession)
        .where(AuthSession.owner_id == owner_id, AuthSession.kind == kind, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def cookie_lifetime(kind: Kind) -> int:
    match kind:
        case "guest":
            return int(GUEST_IDLE.total_seconds())
        case "account":
            return int(ACCOUNT_LIFETIME.total_seconds())
        case _:
            assert_never(kind)


def begin_request(request: Request) -> None:
    """Called by the middleware before any handler, so every later step can queue cookies and record identity."""
    request.state.cookie_writes = []
    request.state.auth = None


def queue_cookie(request: Request, write: CookieWrite) -> None:
    request.state.cookie_writes.append(write)


def adopt(request: Request, auth: Auth) -> None:
    """Make this credential the browser's, and the one this response is labelled with."""
    request.state.auth = auth
    queue_cookie(request, CookieWrite(SESSION_COOKIE, auth.token, cookie_lifetime(auth.kind), "/"))


def park_guest(request: Request, guest: Auth) -> None:
    queue_cookie(request, CookieWrite(PARKED_GUEST_COOKIE, guest.token, cookie_lifetime("guest"), AUTH_COOKIE_PATH))


def forget_parked_guest(request: Request) -> None:
    queue_cookie(request, CookieWrite(PARKED_GUEST_COOKIE, None, 0, AUTH_COOKIE_PATH))


def session_ended() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail={"code": "session_ended", "message": "Your session has ended. Reload the page to continue."},
    )


def current_auth(request: Request, db: Annotated[Session, Depends(get_db)]) -> Auth:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise session_ended()
    result = authenticate(db, token, now_utc())
    if not isinstance(result, Auth):
        raise session_ended()
    request.state.auth = result
    return result


def sign_in_required() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail={"code": "sign_in_required", "message": "Sign in to submit your answer."},
    )


def require_account(auth: Auth) -> Auth:
    """Judgments belong to accounts. A guest may read and prepare, and is asked to sign in to submit."""
    if auth.kind != "account":
        raise sign_in_required()
    return auth


def current_account(auth: Annotated[Auth, Depends(current_auth)]) -> Auth:
    return require_account(auth)


def current_owner(auth: Annotated[Auth, Depends(current_auth)]) -> str:
    return auth.owner_id


CurrentAuth = Annotated[Auth, Depends(current_auth)]
OwnerId = Annotated[str, Depends(current_owner)]
AccountAuth = Annotated[Auth, Depends(current_account)]
Database = Annotated[Session, Depends(get_db)]
