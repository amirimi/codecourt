"""A controlled OpenID Connect provider for tests. Never part of a production deployment.

It speaks the authorization-code flow with PKCE the way Google does, so CodeCourt runs the same Authlib path against
it. The browser meets it at its public base, and CodeCourt's server reaches its token and key endpoints at an
internal base. The authorization page offers named test people, a Cancel button, and people whose ID tokens are
deliberately wrong in one way each, so tests can prove CodeCourt rejects them.

    uvicorn tests.support.oidc_provider:app --host 0.0.0.0 --port 9400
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

from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.routing import Route


PUBLIC_BASE = os.environ.get("OIDC_PUBLIC_BASE", "http://127.0.0.1:9400")
INTERNAL_BASE = os.environ.get("OIDC_INTERNAL_BASE", PUBLIC_BASE)
CLIENT_ID = os.environ.get("OIDC_CLIENT_ID", "codecourt-test-client")
CLIENT_SECRET = os.environ.get("OIDC_CLIENT_SECRET", "codecourt-test-secret")
REDIRECT_URIS = os.environ.get("OIDC_REDIRECT_URIS", "http://127.0.0.1:8000/api/auth/callback").split()
CODE_LIFETIME = 60
CUSTOM_SUBJECT = re.compile(r"^[a-z0-9-]{3,40}$")
PHOTOS = "https://photos.example.test"
KEY_ID = "test-key"
SIGNING_KEY = RSAKey.generate_key(2048, parameters={"kid": KEY_ID, "use": "sig", "alg": "RS256"}, private=True)
FORGED_KEY = RSAKey.generate_key(2048, parameters={"kid": KEY_ID, "use": "sig", "alg": "RS256"}, private=True)


@dataclass(frozen=True)
class Person:
    key: str
    subject: str
    email: str
    name: str
    flaw: str | None = None
    picture: str | None = None


PEOPLE = {
    person.key: person
    for person in (
        Person("alice", "alice-subject", "alice@example.test", "Alice Tester", picture=f"{PHOTOS}/alice.png"),
        Person("bob", "bob-subject", "bob@example.test", "Bob Tester", picture=f"{PHOTOS}/bob.png"),
        Person("wrong-audience", "mallory-subject", "mallory@example.test", "Wrong Audience", "audience"),
        Person("wrong-issuer", "mallory-subject", "mallory@example.test", "Wrong Issuer", "issuer"),
        Person("expired", "mallory-subject", "mallory@example.test", "Expired Token", "expired"),
        Person("bad-signature", "mallory-subject", "mallory@example.test", "Bad Signature", "signature"),
        Person("wrong-nonce", "mallory-subject", "mallory@example.test", "Wrong Nonce", "nonce"),
    )
}


@dataclass(frozen=True)
class Grant:
    person: Person
    nonce: str
    challenge: str
    redirect_uri: str
    expires: float


GRANTS: dict[str, Grant] = {}
OPEN_TO_PAGES = {"Access-Control-Allow-Origin": "*"}


def metadata(_: Request) -> JSONResponse:
    return JSONResponse(
        {
            "issuer": PUBLIC_BASE,
            "authorization_endpoint": f"{PUBLIC_BASE}/authorize",
            "token_endpoint": f"{INTERNAL_BASE}/token",
            "jwks_uri": f"{INTERNAL_BASE}/jwks",
            "response_types_supported": ["code"],
            "subject_types_supported": ["public"],
            "id_token_signing_alg_values_supported": ["RS256"],
            "scopes_supported": ["openid", "email", "profile"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"],
        }
    )


def jwks(_: Request) -> JSONResponse:
    return JSONResponse(KeySet([SIGNING_KEY]).as_dict(private=False))


def refuse(message: str, status: int = 400) -> HTMLResponse:
    return HTMLResponse(f"<p>{html.escape(message)}</p>", status_code=status)


def authorize(request: Request) -> HTMLResponse:
    params = request.query_params
    if params.get("client_id") != CLIENT_ID or params.get("redirect_uri") not in REDIRECT_URIS:
        return refuse("Unknown client or redirect URI.")
    if params.get("response_type") != "code" or params.get("code_challenge_method") != "S256":
        return refuse("Only the authorization-code flow with PKCE S256 is supported.")
    hidden = "".join(
        f'<input type="hidden" name="{name}" value="{html.escape(params.get(name, ""))}">'
        for name in ("state", "nonce", "code_challenge", "redirect_uri")
    )
    buttons = "".join(
        f'<button name="person" value="{person.key}">Continue as {html.escape(person.name)}</button>'
        for person in PEOPLE.values()
    )
    custom = (
        '<label>Someone else <input name="subject" aria-label="Test person" pattern="[a-z0-9-]{3,40}"></label>'
        '<label>Their photo <input name="picture" aria-label="Test picture"></label>'
        '<button name="person" value="custom">Continue as this person</button>'
    )
    return HTMLResponse(
        "<!doctype html><title>Test sign-in</title><h1>Test sign-in provider</h1>"
        f'<form method="post" action="/authorize/decide">{hidden}{buttons}{custom}'
        '<button name="person" value="cancel">Cancel</button></form>'
    )


def custom_person(subject: str, picture: str) -> Person:
    """Someone the test names. Their photo claim is sent exactly as given, so a test can send a malformed one."""
    photo = None
    if picture:
        photo = picture
    return Person("custom", subject, f"{subject}@example.test", subject.replace("-", " ").title(), picture=photo)


async def decide(request: Request) -> RedirectResponse | HTMLResponse:
    form = await request.form()
    redirect_uri = str(form.get("redirect_uri", ""))
    if redirect_uri not in REDIRECT_URIS:
        return refuse("Unknown redirect URI.")
    state = str(form.get("state", ""))
    choice = str(form.get("person", ""))
    if choice == "cancel":
        return RedirectResponse(f"{redirect_uri}?{urlencode({'error': 'access_denied', 'state': state})}", 303)
    person = PEOPLE.get(choice)
    if choice == "custom":
        subject = str(form.get("subject", ""))
        if not CUSTOM_SUBJECT.match(subject):
            return refuse("A test person needs 3 to 40 lowercase letters, digits or hyphens.")
        person = custom_person(subject, str(form.get("picture", "")))
    if person is None:
        return refuse("Unknown person.")
    code = secrets.token_urlsafe(24)
    GRANTS[code] = Grant(
        person=person,
        nonce=str(form.get("nonce", "")),
        challenge=str(form.get("code_challenge", "")),
        redirect_uri=redirect_uri,
        expires=time.time() + CODE_LIFETIME,
    )
    return RedirectResponse(f"{redirect_uri}?{urlencode({'code': code, 'state': state})}", 303)


def client_credentials(request: Request, form: dict[str, str]) -> tuple[str, str]:
    header = request.headers.get("authorization", "")
    if header.startswith("Basic "):
        decoded = base64.b64decode(header.removeprefix("Basic ")).decode()
        client_id, _, secret = decoded.partition(":")
        return client_id, secret
    return form.get("client_id", ""), form.get("client_secret", "")


def pkce_matches(verifier: str, challenge: str) -> bool:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == challenge


def id_token(grant: Grant) -> str:
    now = int(time.time())
    person = grant.person
    claims = {
        "iss": PUBLIC_BASE,
        "sub": person.subject,
        "aud": CLIENT_ID,
        "iat": now,
        "exp": now + 600,
        "nonce": grant.nonce,
        "email": person.email,
        "email_verified": True,
        "name": person.name,
    }
    if person.picture is not None:
        claims["picture"] = person.picture
    key = SIGNING_KEY
    match person.flaw:
        case "audience":
            claims["aud"] = "someone-else"
        case "issuer":
            claims["iss"] = "https://issuer.invalid"
        case "expired":
            claims["iat"] = now - 7200
            claims["exp"] = now - 3600
        case "signature":
            key = FORGED_KEY
        case "nonce":
            claims["nonce"] = "not-the-nonce"
        case _:
            pass
    return jwt.encode({"alg": "RS256", "kid": KEY_ID}, claims, key)


async def token(request: Request) -> JSONResponse:
    form = {key: str(value) for key, value in (await request.form()).items()}
    client_id, secret = client_credentials(request, form)
    if client_id != CLIENT_ID or secret != CLIENT_SECRET:
        return JSONResponse({"error": "invalid_client"}, status_code=401)
    grant = GRANTS.pop(form.get("code", ""), None)
    if grant is None or grant.expires < time.time():
        return JSONResponse({"error": "invalid_grant"}, status_code=400)
    if form.get("redirect_uri") != grant.redirect_uri or not pkce_matches(form.get("code_verifier", ""), grant.challenge):
        return JSONResponse({"error": "invalid_grant"}, status_code=400)
    return JSONResponse(
        {
            "access_token": secrets.token_urlsafe(24),
            "token_type": "Bearer",
            "expires_in": 600,
            "scope": "openid email profile",
            "id_token": id_token(grant),
        }
    )


async def one_tap(request: Request) -> JSONResponse:
    """The credential Google's One Tap hands the page, minted for a test person and the page's nonce."""
    body = await request.json()
    subject = str(body.get("subject", ""))
    person = PEOPLE.get(str(body.get("person", "")))
    if person is None and CUSTOM_SUBJECT.match(subject):
        person = custom_person(subject, str(body.get("picture", "")))
    if person is None:
        return JSONResponse({"error": "unknown person"}, status_code=400, headers=OPEN_TO_PAGES)
    grant = Grant(person=person, nonce=str(body.get("nonce", "")), challenge="", redirect_uri="", expires=time.time())
    return JSONResponse({"credential": id_token(grant)}, headers=OPEN_TO_PAGES)


def one_tap_preflight(_: Request) -> JSONResponse:
    return JSONResponse({}, headers={**OPEN_TO_PAGES, "Access-Control-Allow-Methods": "POST", "Access-Control-Allow-Headers": "content-type"})


app = Starlette(
    routes=[
        Route("/one-tap", one_tap, methods=["POST"]),
        Route("/one-tap", one_tap_preflight, methods=["OPTIONS"]),
        Route("/.well-known/openid-configuration", metadata),
        Route("/jwks", jwks),
        Route("/authorize", authorize),
        Route("/authorize/decide", decide, methods=["POST"]),
        Route("/token", token, methods=["POST"]),
    ]
)
