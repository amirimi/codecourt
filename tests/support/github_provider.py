"""A controlled GitHub for tests. Never part of a production deployment.

It speaks GitHub's OAuth web flow with PKCE and answers `/user`, `/user/repos`, the root listing and files of each
repository, and repository search by topic for the token it issued. The browser meets its authorize page at its
public base, and CodeCourt's server reaches its token and API endpoints at an internal base. A test person is named by
login. A login starting `repos-down-` gets a failing repository list, one starting `user-down-` gets a failing user,
and one starting `flaky-` gets a 502 for the first listing of each repository, so tests can prove how CodeCourt handles
each. Search answers a fixed count for each topic.

    uvicorn tests.support.github_provider:app --host 0.0.0.0 --port 9500
"""

from __future__ import annotations

import base64
import hashlib
import html
import os
import re
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from starlette.routing import Route


CLIENT_ID = os.environ.get("GITHUB_FAKE_CLIENT_ID", "codecourt-github-client")
CLIENT_SECRET = os.environ.get("GITHUB_FAKE_CLIENT_SECRET", "codecourt-github-secret")
REDIRECT_URI = os.environ.get("GITHUB_FAKE_REDIRECT_URI", "http://127.0.0.1:8000/api/auth/github/callback")
CODE_LIFETIME = 60
LOGIN = re.compile(r"^[a-z0-9-]{3,39}$")
AVATARS = "https://avatars.example.test"


@dataclass(frozen=True)
class Grant:
    login: str
    challenge: str
    redirect_uri: str
    expires: float


GRANTS: dict[str, Grant] = {}
TOKENS: dict[str, str] = {}


def user_id(login: str) -> int:
    return int(hashlib.sha256(login.encode()).hexdigest()[:12], 16)


def refuse(message: str, status: int = 400) -> HTMLResponse:
    return HTMLResponse(f"<p>{html.escape(message)}</p>", status_code=status)


def authorize(request: Request) -> HTMLResponse:
    params = request.query_params
    if params.get("client_id") != CLIENT_ID or params.get("redirect_uri") != REDIRECT_URI:
        return refuse("Unknown client or redirect URI.")
    if params.get("scope"):
        return refuse("CodeCourt must ask for no scopes.")
    if params.get("code_challenge_method") != "S256":
        return refuse("PKCE S256 is required.")
    hidden = "".join(
        f'<input type="hidden" name="{name}" value="{html.escape(params.get(name, ""))}">'
        for name in ("state", "code_challenge", "redirect_uri")
    )
    return HTMLResponse(
        "<!doctype html><title>Test GitHub</title><h1>Test GitHub</h1>"
        f'<form method="post" action="/login/oauth/decide">{hidden}'
        '<label>Login <input name="login" aria-label="GitHub login" pattern="[a-z0-9-]{3,39}"></label>'
        '<button name="choice" value="authorize">Authorize CodeCourt</button>'
        '<button name="choice" value="cancel">Cancel</button></form>'
    )


async def decide(request: Request) -> RedirectResponse | HTMLResponse:
    form = await request.form()
    redirect_uri = str(form.get("redirect_uri", ""))
    if redirect_uri != REDIRECT_URI:
        return refuse("Unknown redirect URI.")
    state = str(form.get("state", ""))
    if form.get("choice") == "cancel":
        query = {"error": "access_denied", "error_description": "The user has denied your application access.", "state": state}
        return RedirectResponse(f"{redirect_uri}?{urlencode(query)}", 303)
    login = str(form.get("login", ""))
    if not LOGIN.match(login):
        return refuse("A test login needs 3 to 39 lowercase letters, digits or hyphens.")
    code = secrets.token_urlsafe(24)
    GRANTS[code] = Grant(
        login=login,
        challenge=str(form.get("code_challenge", "")),
        redirect_uri=redirect_uri,
        expires=time.time() + CODE_LIFETIME,
    )
    return RedirectResponse(f"{redirect_uri}?{urlencode({'code': code, 'state': state})}", 303)


def pkce_matches(verifier: str, challenge: str) -> bool:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == challenge


async def access_token(request: Request) -> JSONResponse:
    form = {key: str(value) for key, value in (await request.form()).items()}
    if form.get("client_id") != CLIENT_ID or form.get("client_secret") != CLIENT_SECRET:
        return JSONResponse({"error": "incorrect_client_credentials"})
    grant = GRANTS.pop(form.get("code", ""), None)
    if grant is None or grant.expires < time.time() or form.get("redirect_uri") != grant.redirect_uri:
        return JSONResponse({"error": "bad_verification_code"})
    if not pkce_matches(form.get("code_verifier", ""), grant.challenge):
        return JSONResponse({"error": "bad_verification_code"})
    token = f"gho_{secrets.token_urlsafe(24)}"
    TOKENS[token] = grant.login
    return JSONResponse({"access_token": token, "token_type": "bearer", "scope": ""})


def bearer_login(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer "):
        return None
    return TOKENS.get(header.removeprefix("Bearer "))


def repositories(login: str) -> list[dict[str, object]]:
    def repository(name: str, language: str | None, topics: list[str], pushed: str, fork: bool = False, archived: bool = False):
        return {
            "name": name,
            "full_name": f"{login}/{name}",
            "language": language,
            "topics": topics,
            "pushed_at": pushed,
            "stargazers_count": 3,
            "fork": fork,
            "archived": archived,
            "private": False,
        }

    return [
        repository("service", "Python", ["asyncio", "http"], "2026-10-01T10:00:00Z"),
        repository("cli", "Go", ["cli", "open-source-contributions"], "2026-09-20T10:00:00Z"),
        repository("scripts", "Python", [], "2026-08-01T10:00:00Z"),
        repository("forked-lib", "Rust", ["parser"], "2026-07-01T10:00:00Z", fork=True),
        repository("old-site", "JavaScript", ["website"], "2020-01-01T10:00:00Z", archived=True),
    ]


FILES: dict[str, dict[str, str]] = {
    "service": {
        "pyproject.toml": '[project]\nname = "service"\ndependencies = ["fastapi>=0.110", "six", "pydantic"]\n',
        "uv.lock": 'version = 1\n[[package]]\nname = "starlette"\n',
        "README.md": "# service\n",
    },
    "cli": {"go.mod": "module example.com/cli\nrequire (\n\tgithub.com/gin-gonic/gin v1.9.1\n\tgolang.org/x/sync v0.7.0 // indirect\n)\n"},
    "scripts": {"requirements.txt": "django==5.0\n"},
}
LISTED: set[tuple[str, str]] = set()


def contents(request: Request) -> JSONResponse | PlainTextResponse:
    """A repository's root listing, or one root file as raw text."""
    login = bearer_login(request)
    if login is None:
        return JSONResponse({"message": "Bad credentials"}, status_code=401)
    owner = request.path_params["owner"]
    name = request.path_params["name"]
    files = FILES.get(name)
    if owner != login or files is None:
        return JSONResponse({"message": "Not Found"}, status_code=404)
    path = request.path_params.get("path")
    if path is None:
        if login.startswith("flaky-") and (login, name) not in LISTED:
            LISTED.add((login, name))
            return JSONResponse({"message": "Server Error"}, status_code=502)
        listing = [{"name": file, "path": file, "type": "file", "size": len(text)} for file, text in files.items()]
        listing.append({"name": "src", "path": "src", "type": "dir", "size": 0})
        return JSONResponse(listing)
    if path not in files:
        return JSONResponse({"message": "Not Found"}, status_code=404)
    if request.headers.get("accept") != "application/vnd.github.raw":
        return JSONResponse({"message": "CodeCourt must ask for the raw file."}, status_code=415)
    return PlainTextResponse(files[path])


TOPIC_COUNTS = {
    "python": 998_532,
    "go": 100_440,
    "http": 48_000,
    "cli": 25_000,
    "asyncio": 8_026,
    "fastapi": 120_157,
    "django": 90_000,
    "gin": 9_000,
    "pydantic": 3_000,
    "open-source-contributions": 57,
}
TOPIC = re.compile(r"^topic:([a-z0-9][a-z0-9-]{0,49})$")


def search_repositories(request: Request) -> JSONResponse:
    """The number of public repositories carrying one topic, with no items, as CodeCourt asks for it."""
    login = bearer_login(request)
    if login is None:
        return JSONResponse({"message": "Bad credentials"}, status_code=401)
    match = TOPIC.match(request.query_params.get("q", ""))
    if match is None or request.query_params.get("per_page") != "1":
        return JSONResponse({"message": "CodeCourt must ask for one topic and one result."}, status_code=422)
    total = TOPIC_COUNTS.get(match.group(1), 2_000)
    return JSONResponse({"total_count": total, "incomplete_results": False, "items": []})


def user(request: Request) -> JSONResponse:
    login = bearer_login(request)
    if login is None:
        return JSONResponse({"message": "Bad credentials"}, status_code=401)
    if login.startswith("user-down-"):
        return JSONResponse({"message": "Server Error"}, status_code=502)
    name = None
    if not login.startswith("noname-"):
        name = login.replace("-", " ").title()
    return JSONResponse(
        {
            "id": user_id(login),
            "login": login,
            "name": name,
            "avatar_url": f"{AVATARS}/{login}.png",
            "email": None,
            "public_repos": 5,
        }
    )


def user_repos(request: Request) -> JSONResponse:
    login = bearer_login(request)
    if login is None:
        return JSONResponse({"message": "Bad credentials"}, status_code=401)
    query = request.query_params
    if query.get("type") != "owner" or query.get("sort") != "pushed" or query.get("per_page") != "100":
        return JSONResponse({"message": "CodeCourt must ask for owned repositories, most recently pushed, 100 per page."}, status_code=422)
    if login.startswith("repos-down-"):
        return JSONResponse({"message": "Server Error"}, status_code=502)
    return JSONResponse(repositories(login))


def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


app = Starlette(
    routes=[
        Route("/health", health),
        Route("/login/oauth/authorize", authorize),
        Route("/login/oauth/decide", decide, methods=["POST"]),
        Route("/login/oauth/access_token", access_token, methods=["POST"]),
        Route("/user", user),
        Route("/user/repos", user_repos),
        Route("/repos/{owner}/{name}/contents", contents),
        Route("/repos/{owner}/{name}/contents/{path}", contents),
        Route("/search/repositories", search_repositories),
    ]
)
