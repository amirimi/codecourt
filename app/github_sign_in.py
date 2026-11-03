"""GitHub sign-in and connection, and the public repository snapshot each one reads.

Both flows run in this order. `POST /api/auth/github/login`, from a guest, or `POST /api/auth/github/connect`, from
a signed-in account, records the flow and returns GitHub's authorization URL with no scopes. GitHub sends the
browser to `GET /api/auth/github/callback`, where LiCode exchanges the code, reads `/user` and one page of
`/user/repos` with the token, and drops the token. A sign-in then runs the same transaction as Google's, and a
connection attaches the identity to the account. Either way the snapshot replaces the previous one, unless the
repository read failed. The page then reads `GET /api/auth/outcome` once.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, assert_never

import httpx2
from authlib.integrations.starlette_client import OAuth, StarletteOAuth2App
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.accounts import (
    ConnectRefusal,
    ProviderIdentity,
    SignedIn,
    connect_github,
    disconnect_github,
    find_identity,
    picture_url,
    save_snapshot,
    sign_in,
)
from app.auth import (
    CALLBACK_FAILURES,
    OUTCOME_KEY,
    claim_payload,
    keep_guest_cookie,
    me_payload,
    safe_return_path,
    starting_guest,
    with_marker,
)
from app.config import CONFIG, GitHub
from app.db import SessionLocal
from app.dependency_reader import Reading, recent_names, start_reading
from app.github_requests import ONE_ATTEMPT, github_get
from app.identity import HOME_PATH, SESSION_COOKIE, Auth, CurrentAuth, Database, adopt, authenticate, now_utc


router = APIRouter(prefix="/api")
GITHUB_ISSUER = "https://github.com"
CLIENT_NAME = "github"
PENDING_KEY = "licode_github_pending"
API_TIMEOUT_SECONDS = 10
REPOSITORIES_PER_PAGE = 100
API_HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
Flow = Literal["sign_in", "connect"]


class GitHubLoginPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    return_to: str = Field(default=HOME_PATH, max_length=2000)
    keep_guest_work: bool


class ConnectPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    return_to: str = Field(default=HOME_PATH, max_length=2000)


@dataclass(frozen=True)
class GitHubUser:
    id: int
    login: str
    name: str | None
    avatar_url: str | None
    email: str | None
    public_repos: int

    def identity(self) -> ProviderIdentity:
        name = self.name
        if not name:
            name = self.login
        return ProviderIdentity(
            provider="github",
            issuer=GITHUB_ISSUER,
            subject=str(self.id),
            email=self.email,
            name=name,
            picture=picture_url(self.avatar_url),
            login=self.login,
        )


def github_client(config: GitHub) -> StarletteOAuth2App:
    client_kwargs: dict[str, object] = {
        "code_challenge_method": "S256",
        "token_endpoint_auth_method": "client_secret_post",
        "timeout": API_TIMEOUT_SECONDS,
    }
    if config.outbound_proxy is not None:
        client_kwargs["proxy"] = config.outbound_proxy
    oauth = OAuth()
    oauth.register(
        CLIENT_NAME,
        client_id=config.client_id,
        client_secret=config.client_secret,
        authorize_url=config.authorize_url,
        access_token_url=config.token_url,
        api_base_url=f"{config.api_base}/",
        client_kwargs=client_kwargs,
    )
    client = oauth.create_client(CLIENT_NAME)
    assert isinstance(client, StarletteOAuth2App), "A registered GitHub client is a Starlette OAuth 2 app."
    return client


def build_client() -> StarletteOAuth2App | None:
    if CONFIG.github is None:
        return None
    return github_client(CONFIG.github)


CLIENT = build_client()


def configured() -> tuple[StarletteOAuth2App, GitHub]:
    """GitHub's client, or a 404, so a server without GitHub shows no trace of it."""
    if CLIENT is None or CONFIG.github is None:
        raise HTTPException(status_code=404, detail="Not found.")
    return CLIENT, CONFIG.github


def text_or_none(value: object) -> str | None:
    if isinstance(value, str) and value:
        return value
    return None


def parse_user(payload: object) -> GitHubUser:
    if not isinstance(payload, dict):
        raise ValueError("GitHub's user is not an object.")
    user_id = payload.get("id")
    login = payload.get("login")
    public_repos = payload.get("public_repos")
    if not isinstance(user_id, int) or not isinstance(login, str) or not login or not isinstance(public_repos, int):
        raise ValueError("GitHub's user lacks an id, a login or a repository count.")
    return GitHubUser(
        id=user_id,
        login=login,
        name=text_or_none(payload.get("name")),
        avatar_url=text_or_none(payload.get("avatar_url")),
        email=text_or_none(payload.get("email")),
        public_repos=public_repos,
    )


def parse_repository(payload: object) -> dict[str, object] | None:
    """One owned, active repository as the snapshot keeps it, or None for a fork, an archive or a malformed entry."""
    if not isinstance(payload, dict) or payload.get("fork") is not False or payload.get("archived") is not False:
        return None
    name = payload.get("name")
    topics = payload.get("topics")
    stars = payload.get("stargazers_count")
    if not isinstance(name, str) or not isinstance(topics, list) or not isinstance(stars, int):
        return None
    return {
        "name": name,
        "language": text_or_none(payload.get("language")),
        "topics": [topic for topic in topics if isinstance(topic, str)],
        "pushed_at": text_or_none(payload.get("pushed_at")),
        "stargazers_count": stars,
    }


def parse_repositories(payload: object) -> list[dict[str, object]]:
    if not isinstance(payload, list):
        raise ValueError("GitHub's repositories are not a list.")
    kept = [parse_repository(entry) for entry in payload[:REPOSITORIES_PER_PAGE]]
    return [repository for repository in kept if repository is not None]


async def read_user(client: StarletteOAuth2App, token: dict) -> GitHubUser:
    response = await github_get(lambda: client.get("user", token=token, headers=API_HEADERS), ONE_ATTEMPT, None)
    response.raise_for_status()
    return parse_user(response.json())


async def read_repositories(client: StarletteOAuth2App, token: dict) -> list[dict[str, object]] | None:
    """The 100 owned repositories pushed most recently, or None when GitHub fails, so the old snapshot stays."""
    try:
        response = await github_get(
            lambda: client.get(
                "user/repos",
                token=token,
                headers=API_HEADERS,
                params={"type": "owner", "sort": "pushed", "per_page": REPOSITORIES_PER_PAGE},
            ),
            ONE_ATTEMPT,
            None,
        )
        response.raise_for_status()
        return parse_repositories(response.json())
    except (httpx2.HTTPError, ValueError):
        return None


def keep_snapshot(db: Session, user: GitHubUser, repositories: list[dict[str, object]] | None) -> None:
    if repositories is None:
        return
    identity = find_identity(db, user.identity())
    assert identity is not None, "The GitHub identity exists once its sign-in or connection committed."
    save_snapshot(db, identity.id, user.public_repos, repositories, now_utc())


def reading_for(user: GitHubUser) -> Reading | None:
    """The dependency read for the snapshot this callback just stored, or None when it stored none."""
    with SessionLocal() as db:
        identity = find_identity(db, user.identity())
        if identity is None or identity.snapshot is None:
            return None
        names = recent_names(identity.snapshot.repositories, now_utc())
        return Reading(identity_id=identity.id, login=user.login, fetched_at=identity.snapshot.fetched_at, repositories=names)


async def read_dependencies_later(github: GitHub, token: dict, user: GitHubUser) -> None:
    """Start reading dependency files in the background. The person never waits for it."""
    reading = await run_in_threadpool(reading_for, user)
    if reading is None or not reading.repositories:
        return
    start_reading(github, str(token["access_token"]), reading)


def finish_github_sign_in(
    token: str | None,
    guest_credential: str,
    keep: bool,
    user: GitHubUser,
    repositories: list[dict[str, object]] | None,
) -> tuple[SignedIn, Auth | None]:
    """Sign in through the GitHub identity, then keep its snapshot. Runs in a worker thread."""
    with SessionLocal() as db:
        now = now_utc()
        guest = starting_guest(db, token, guest_credential, now)
        signed_in = sign_in(db, user.identity(), guest, keep, "github", now)
        keep_snapshot(db, user, repositories)
        return signed_in, guest


def finish_connect(
    token: str | None, account_id: str, user: GitHubUser, repositories: list[dict[str, object]] | None
) -> ConnectRefusal | Literal["connected", "signed_out"]:
    """Attach the GitHub identity to the account that asked, if this browser is still signed in to it."""
    with SessionLocal() as db:
        now = now_utc()
        found = None
        if token:
            found = authenticate(db, token, now)
        if not isinstance(found, Auth) or found.account_id != account_id:
            return "signed_out"
        connected = connect_github(db, account_id, user.identity(), now)
        if isinstance(connected, str):
            db.rollback()
            return connected
        db.commit()
        keep_snapshot(db, user, repositories)
        return "connected"


def connect_outcome(
    connected: ConnectRefusal | Literal["connected", "signed_out"], user: GitHubUser
) -> dict[str, object]:
    match connected:
        case "connected":
            return {"status": "connected", "login": user.login}
        case "signed_out":
            return {"status": "failed"}
        case "taken" | "other_connected":
            return {"status": "connect_refused", "reason": connected}
        case _:
            assert_never(connected)


def pending_flow(request: Request) -> dict | None:
    pending = request.session.get(PENDING_KEY)
    if not isinstance(pending, dict) or pending.get("state") != request.query_params.get("state"):
        return None
    return pending


def finish(request: Request, result: dict[str, object], return_to: str) -> RedirectResponse:
    request.session.clear()
    request.session[OUTCOME_KEY] = result
    return RedirectResponse(with_marker(return_to), status_code=303)


async def start(request: Request, flow: Flow, return_to: str, extra: dict[str, object]) -> dict[str, str]:
    client, github = configured()
    authorization = await client.create_authorization_url(github.callback_url)
    await client.save_authorize_data(request, redirect_uri=github.callback_url, **authorization)
    request.session[PENDING_KEY] = {
        "state": authorization["state"],
        "flow": flow,
        "return_to": safe_return_path(return_to),
        **extra,
    }
    return {"authorize_url": authorization["url"]}


@router.post("/auth/github/login")
async def login(request: Request, payload: GitHubLoginPayload, auth: CurrentAuth) -> dict[str, str]:
    configured()
    if auth.kind != "guest":
        raise HTTPException(status_code=409, detail="This browser is already signed in.")
    extra = {"keep": payload.keep_guest_work, "guest_credential": auth.credential_id}
    return await start(request, "sign_in", payload.return_to, extra)


@router.post("/auth/github/connect")
async def connect(request: Request, payload: ConnectPayload, auth: CurrentAuth) -> dict[str, str]:
    configured()
    if auth.account_id is None:
        raise HTTPException(status_code=409, detail="Sign in before connecting GitHub.")
    return await start(request, "connect", payload.return_to, {"account_id": auth.account_id})


@router.get("/auth/github/callback")
async def callback(request: Request) -> RedirectResponse:
    client, github = configured()
    pending = pending_flow(request)
    if pending is None:
        return finish(request, {"status": "failed"}, HOME_PATH)
    return_to = safe_return_path(str(pending["return_to"]))
    if request.query_params.get("error") == "access_denied":
        return finish(request, {"status": "cancelled"}, return_to)
    try:
        token = await client.authorize_access_token(request)
        user = await read_user(client, token)
    except CALLBACK_FAILURES:
        return finish(request, {"status": "failed"}, return_to)
    repositories = await read_repositories(client, token)
    session_token = request.cookies.get(SESSION_COOKIE)
    if pending["flow"] == "connect":
        connected = await run_in_threadpool(finish_connect, session_token, str(pending["account_id"]), user, repositories)
        if connected == "connected" and repositories is not None:
            await read_dependencies_later(github, token, user)
        return finish(request, connect_outcome(connected, user), return_to)
    signed_in, guest = await run_in_threadpool(
        finish_github_sign_in,
        session_token,
        str(pending["guest_credential"]),
        bool(pending["keep"]),
        user,
        repositories,
    )
    adopt(request, signed_in.auth)
    keep_guest_cookie(request, guest, signed_in)
    if repositories is not None:
        await read_dependencies_later(github, token, user)
    return finish(
        request,
        {"status": "signed_in", "email": signed_in.email, "claim": claim_payload(signed_in.claim)},
        return_to,
    )


@router.post("/account/github/disconnect")
def disconnect(auth: CurrentAuth, db: Database) -> dict[str, object]:
    configured()
    if auth.account_id is None:
        raise HTTPException(status_code=409, detail="This browser is not signed in.")
    match disconnect_github(db, auth.account_id):
        case None:
            return me_payload(db, auth, None)
        case "not_connected":
            raise HTTPException(status_code=409, detail="No GitHub account is connected.")
        case "only_identity":
            raise HTTPException(status_code=409, detail="GitHub is the only way into this account. Delete the account instead.")
        case refused:
            assert_never(refused)
