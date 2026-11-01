"""Identity routes: who am I, sign in with the configured OpenID provider, sign out, export and delete.

Sign-in runs in this order. `POST /api/auth/login` records the return path, the keep choice and the guest
credential that asked, and returns the provider's authorization URL. Authlib keeps state, nonce and the PKCE
verifier in the short-lived `licode_oauth` cookie. The provider sends the browser to `GET /api/auth/callback`,
where Authlib exchanges the code and validates the ID token, and `app.accounts.sign_in` claims or parks the guest
and issues an account credential. The page then reads `GET /api/auth/outcome` once.
"""

from __future__ import annotations

import secrets
from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

import httpx2
from authlib.common.errors import AuthlibBaseError
from authlib.integrations.starlette_client import OAuth, StarletteOAuth2App
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from joserfc.errors import JoseError
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.accounts import (
    Claim,
    ProviderIdentity,
    SignedIn,
    SignInMethod,
    delete_activity,
    export_activity,
    github_payload,
    picture_url,
    providers_of,
    sign_in,
    work_of,
)
from app.config import CONFIG, GOOGLE_METADATA_URL, SignIn
from app.db import Account, SessionLocal
from app.identity import (
    HOME_PATH,
    PARKED_GUEST_COOKIE,
    SESSION_COOKIE,
    Auth,
    CurrentAuth,
    Database,
    adopt,
    authenticate,
    forget_parked_guest,
    now_utc,
    park_guest,
    revoke,
    revoke_owner,
    start_guest,
)


router = APIRouter(prefix="/api")
PENDING_KEY = "licode_pending"
OUTCOME_KEY = "licode_outcome"
ONE_TAP_NONCE_KEY = "licode_one_tap_nonce"
PROVIDER_NAME = "provider"
GOOGLE_LEGACY_ISSUER = "accounts.google.com"
DELETE_CONFIRMATION = "delete my activity"
CALLBACK_FAILURES = (AuthlibBaseError, JoseError, httpx2.HTTPError, KeyError, ValueError)
Outcome = Literal["signed_in", "cancelled", "failed"]


class LoginPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    return_to: str = Field(default=HOME_PATH, max_length=2000)
    keep_guest_work: bool


class OneTapPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    credential: str = Field(min_length=1, max_length=8192)


class DeletePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm: str = Field(max_length=100)


def client_options(sign_in_config: SignIn) -> dict[str, str]:
    options = {"scope": "openid email profile", "code_challenge_method": "S256"}
    if sign_in_config.outbound_proxy is not None:
        options["proxy"] = sign_in_config.outbound_proxy
    return options


def provider_client(sign_in_config: SignIn) -> StarletteOAuth2App:
    oauth = OAuth()
    oauth.register(
        PROVIDER_NAME,
        client_id=sign_in_config.client_id,
        client_secret=sign_in_config.client_secret,
        server_metadata_url=sign_in_config.metadata_url,
        client_kwargs=client_options(sign_in_config),
    )
    client = oauth.create_client(PROVIDER_NAME)
    assert isinstance(client, StarletteOAuth2App), "A registered OpenID client is a Starlette OAuth 2 app."
    return client


def build_client() -> StarletteOAuth2App | None:
    if CONFIG.sign_in is None:
        return None
    return provider_client(CONFIG.sign_in)


CLIENT = build_client()


def configured() -> tuple[StarletteOAuth2App, SignIn]:
    if CLIENT is None or CONFIG.sign_in is None:
        raise HTTPException(status_code=503, detail="Sign-in is not available on this server.")
    return CLIENT, CONFIG.sign_in


def safe_return_path(value: str) -> str:
    """A same-origin path to send the browser back to, or Home. Never an absolute or protocol-relative URL."""
    if not value.startswith("/") or value.startswith("//") or "\\" in value:
        return HOME_PATH
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        return HOME_PATH
    parts = urlsplit(value)
    if parts.scheme or parts.netloc or parts.path.startswith("/api/"):
        return HOME_PATH
    if parts.query:
        return f"{parts.path}?{parts.query}"
    return parts.path


def with_marker(path: str) -> str:
    separator = "?"
    if "?" in path:
        separator = "&"
    return f"{path}{separator}signin=1"


def accepted_issuers(issuer: str, metadata_url: str) -> list[str]:
    if metadata_url == GOOGLE_METADATA_URL:
        return [issuer, GOOGLE_LEGACY_ISSUER]
    return [issuer]


def work_payload(db: Session, auth: Auth) -> dict[str, int] | None:
    if auth.kind != "guest":
        return None
    work = work_of(db, auth.owner_id)
    return {"practice_calls": work.practice_calls, "investigations": work.investigations, "kept_checks": work.kept_checks}


def me_payload(db: Session, auth: Auth, notice: str | None) -> dict[str, object]:
    account = None
    if auth.account_id is not None:
        row = db.get(Account, auth.account_id)
        assert row is not None, "An account credential names an existing account."
        account = {
            "email": row.email,
            "name": row.name,
            "picture_url": row.picture_url,
            "providers": providers_of(db, row.id),
            "github": github_payload(db, row.id),
            "onboarded": row.onboarded_at is not None,
        }
    one_tap_client_id = None
    if CONFIG.sign_in is not None and auth.kind == "guest":
        one_tap_client_id = CONFIG.sign_in.client_id
    return {
        "owner": {"ref": auth.owner_ref, "kind": auth.kind},
        "account": account,
        "csrf_token": auth.csrf_token,
        "sign_in_available": CLIENT is not None,
        "github_available": CONFIG.github is not None,
        "one_tap_client_id": one_tap_client_id,
        "guest_work": work_payload(db, auth),
        "notice": notice,
    }


def resume_or_start_guest(request: Request, db: Session) -> Auth:
    """The browser's parked guest if it is still valid, otherwise a new guest. Used after an account credential ends."""
    now = now_utc()
    parked = request.cookies.get(PARKED_GUEST_COOKIE)
    forget_parked_guest(request)
    if parked:
        restored = authenticate(db, parked, now)
        if isinstance(restored, Auth) and restored.kind == "guest":
            adopt(request, restored)
            return restored
    guest = start_guest(db, now)
    adopt(request, guest)
    return guest


@router.get("/me")
def me(request: Request, db: Database) -> dict[str, object]:
    """The only place a browser without a live credential gets one."""
    token = request.cookies.get(SESSION_COOKIE)
    notice = None
    if token:
        found = authenticate(db, token, now_utc())
        if isinstance(found, Auth):
            request.state.auth = found
            return me_payload(db, found, None)
        if found is not None and found.kind == "account":
            notice = "session_ended"
            return me_payload(db, resume_or_start_guest(request, db), notice)
    guest = start_guest(db, now_utc())
    adopt(request, guest)
    return me_payload(db, guest, notice)


@router.post("/auth/login")
async def login(request: Request, payload: LoginPayload, auth: CurrentAuth) -> dict[str, str]:
    client, sign_in_config = configured()
    if auth.kind != "guest":
        raise HTTPException(status_code=409, detail="This browser is already signed in.")
    authorization = await client.create_authorization_url(sign_in_config.callback_url)
    await client.save_authorize_data(request, redirect_uri=sign_in_config.callback_url, **authorization)
    request.session[PENDING_KEY] = {
        "state": authorization["state"],
        "return_to": safe_return_path(payload.return_to),
        "keep": payload.keep_guest_work,
        "guest_credential": auth.credential_id,
    }
    return {"authorize_url": authorization["url"]}


def claim_payload(claim: Claim) -> dict[str, object]:
    moved = None
    if claim.moved is not None:
        moved = {
            "practice_calls": claim.moved.practice_calls,
            "investigations": claim.moved.investigations,
            "kept_checks": claim.moved.kept_checks,
        }
    return {
        "mode": claim.mode,
        "moved": moved,
        "dropped_practice_calls": claim.dropped_practice_calls,
        "dropped_carries": claim.dropped_carries,
        "guest_owner_ref": claim.guest_owner_ref,
    }


def starting_guest(db: Session, token: str | None, guest_credential: str, now: datetime) -> Auth | None:
    """The guest that started this sign-in, if this browser still holds that exact credential."""
    if not token:
        return None
    found = authenticate(db, token, now)
    if isinstance(found, Auth) and found.kind == "guest" and found.credential_id == guest_credential:
        return found
    return None


def finish_sign_in(
    token: str | None, guest_credential: str, keep: bool, identity: ProviderIdentity, method: SignInMethod
) -> tuple[SignedIn, Auth | None]:
    """Resolve the guest that started this sign-in, then run the sign-in transaction. Runs in a worker thread."""
    with SessionLocal() as db:
        now = now_utc()
        guest = starting_guest(db, token, guest_credential, now)
        return sign_in(db, identity, guest, keep, method, now), guest


def ended(request: Request, status: Outcome, return_to: str) -> RedirectResponse:
    request.session.clear()
    request.session[OUTCOME_KEY] = {"status": status}
    return RedirectResponse(with_marker(return_to), status_code=303)


@router.get("/auth/callback")
async def callback(request: Request) -> RedirectResponse:
    client, sign_in_config = configured()
    pending = request.session.get(PENDING_KEY)
    if not isinstance(pending, dict) or pending.get("state") != request.query_params.get("state"):
        return ended(request, "failed", HOME_PATH)
    return_to = safe_return_path(str(pending["return_to"]))
    if request.query_params.get("error") == "access_denied":
        return ended(request, "cancelled", return_to)
    try:
        metadata = await client.load_server_metadata()
        issuer = str(metadata["issuer"])
        token = await client.authorize_access_token(
            request,
            claims_options={
                "iss": {"essential": True, "values": accepted_issuers(issuer, sign_in_config.metadata_url)},
                "aud": {"essential": True, "value": sign_in_config.client_id},
            },
        )
        claims = token["userinfo"]
        identity = ProviderIdentity(
            provider="google",
            issuer=issuer,
            subject=str(claims["sub"]),
            email=claims.get("email"),
            name=claims.get("name"),
            picture=picture_url(claims.get("picture")),
        )
    except CALLBACK_FAILURES:
        return ended(request, "failed", return_to)
    signed_in, guest = await run_in_threadpool(
        finish_sign_in,
        request.cookies.get(SESSION_COOKIE),
        str(pending["guest_credential"]),
        bool(pending["keep"]),
        identity,
        "redirect",
    )
    request.session.clear()
    request.session[OUTCOME_KEY] = {"status": "signed_in", "email": signed_in.email, "claim": claim_payload(signed_in.claim)}
    adopt(request, signed_in.auth)
    keep_guest_cookie(request, guest, signed_in)
    return RedirectResponse(with_marker(return_to), status_code=303)


def keep_guest_cookie(request: Request, guest: Auth | None, signed_in: SignedIn) -> None:
    """Park a guest whose work stayed behind, so signing out returns to it. Otherwise forget any parked guest."""
    if guest is not None and signed_in.claim.mode in ("declined", "over_limit"):
        park_guest(request, guest)
    else:
        forget_parked_guest(request)


@router.get("/auth/one-tap")
def one_tap_nonce(request: Request, auth: CurrentAuth) -> dict[str, str]:
    """A single-use nonce the page passes to Google, so only a credential issued for this browser now signs in."""
    configured()
    if auth.kind != "guest":
        raise HTTPException(status_code=409, detail="This browser is already signed in.")
    nonce = secrets.token_urlsafe(24)
    request.session[ONE_TAP_NONCE_KEY] = nonce
    return {"nonce": nonce}


@router.post("/auth/one-tap")
async def one_tap(request: Request, payload: OneTapPayload, auth: CurrentAuth) -> dict[str, object]:
    """Sign a guest in from Google's One Tap credential without leaving the page, keeping the guest's work."""
    client, sign_in_config = configured()
    if auth.kind != "guest":
        raise HTTPException(status_code=409, detail="This browser is already signed in.")
    nonce = request.session.pop(ONE_TAP_NONCE_KEY, None)
    refused = HTTPException(status_code=401, detail="Google's credential could not be verified. Try the sign-in button.")
    if not isinstance(nonce, str):
        raise refused
    try:
        metadata = await client.load_server_metadata()
        issuer = str(metadata["issuer"])
        claims = await client.parse_id_token(
            {"id_token": payload.credential},
            nonce,
            claims_options={
                "iss": {"essential": True, "values": accepted_issuers(issuer, sign_in_config.metadata_url)},
                "aud": {"essential": True, "value": sign_in_config.client_id},
            },
        )
        identity = ProviderIdentity(
            provider="google",
            issuer=issuer,
            subject=str(claims["sub"]),
            email=claims.get("email"),
            name=claims.get("name"),
            picture=picture_url(claims.get("picture")),
        )
    except CALLBACK_FAILURES as failure:
        raise refused from failure
    signed_in, guest = await run_in_threadpool(
        finish_sign_in, request.cookies.get(SESSION_COOKIE), auth.credential_id, True, identity, "one_tap"
    )
    adopt(request, signed_in.auth)
    keep_guest_cookie(request, guest, signed_in)
    with SessionLocal() as db:
        me = me_payload(db, signed_in.auth, None)
    return {"me": me, "claim": claim_payload(signed_in.claim)}


@router.get("/auth/outcome")
def outcome(request: Request) -> dict[str, object]:
    configured()
    result = request.session.pop(OUTCOME_KEY, None)
    if not isinstance(result, dict):
        return {"status": "none"}
    return result


def signed_in_only(auth: Auth) -> None:
    if auth.kind != "account":
        raise HTTPException(status_code=409, detail="This browser is not signed in.")


@router.post("/auth/logout")
def logout(request: Request, auth: CurrentAuth, db: Database) -> dict[str, object]:
    signed_in_only(auth)
    revoke(db, auth.credential_id, now_utc())
    db.commit()
    return me_payload(db, resume_or_start_guest(request, db), None)


@router.post("/auth/logout-everywhere")
def logout_everywhere(request: Request, auth: CurrentAuth, db: Database) -> dict[str, object]:
    signed_in_only(auth)
    revoke_owner(db, auth.owner_id, "account", now_utc())
    db.commit()
    return me_payload(db, resume_or_start_guest(request, db), None)


@router.get("/account/export")
def export(auth: CurrentAuth, db: Database) -> JSONResponse:
    now = now_utc()
    return JSONResponse(
        export_activity(db, auth, now),
        headers={"Content-Disposition": f'attachment; filename="licode-activity-{now:%Y%m%d}.json"'},
    )


@router.post("/account/delete")
def delete(request: Request, payload: DeletePayload, auth: CurrentAuth, db: Database) -> dict[str, object]:
    if payload.confirm != DELETE_CONFIRMATION:
        raise HTTPException(status_code=422, detail=f'Type "{DELETE_CONFIRMATION}" to confirm.')
    delete_activity(db, auth)
    request.state.auth = None
    if auth.kind == "account":
        return me_payload(db, resume_or_start_guest(request, db), None)
    guest = start_guest(db, now_utc())
    adopt(request, guest)
    return me_payload(db, guest, None)
