"""Server configuration. This is the one module that reads the environment, once, when the process starts.

Production is the default. It accepts only Google as the sign-in provider and only an HTTPS public origin. With
no sign-in variables it serves guests only. With some of them missing or invalid it refuses to start, so a
half-configured server never signs anyone in.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, assert_never
from urllib.parse import urlsplit
from uuid import UUID


Environment = Literal["production", "development", "test"]
ENVIRONMENTS: tuple[Environment, ...] = ("production", "development", "test")
GOOGLE_METADATA_URL = "https://accounts.google.com/.well-known/openid-configuration"
SIGN_IN_VARIABLES = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "LICODE_SESSION_SECRET")
MINIMUM_SECRET_LENGTH = 32
DEFAULT_DATABASE_URL = "postgresql+psycopg://licode:licode@database:5432/licode"


class ConfigurationError(RuntimeError):
    pass


@dataclass(frozen=True)
class SignIn:
    client_id: str
    client_secret: str
    metadata_url: str
    session_secret: str
    public_origin: str
    outbound_proxy: str | None

    @property
    def callback_url(self) -> str:
        return f"{self.public_origin}/api/auth/callback"


@dataclass(frozen=True)
class Config:
    environment: Environment
    database_url: str
    public_origin: str | None
    sign_in: SignIn | None
    umami_website_id: str | None

    @property
    def secure_cookies(self) -> bool:
        return self.public_origin is not None and self.public_origin.startswith("https://")


def parse_environment(value: str | None) -> Environment:
    chosen = value or "production"
    for environment in ENVIRONMENTS:
        if environment == chosen:
            return environment
    raise ConfigurationError(f"LICODE_ENVIRONMENT must be one of {', '.join(ENVIRONMENTS)}.")


def parse_origin(value: str | None, environment: Environment) -> str | None:
    if not value:
        return None
    parts = urlsplit(value)
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise ConfigurationError("LICODE_PUBLIC_ORIGIN must be an absolute http or https origin.")
    if parts.path not in ("", "/") or parts.query or parts.fragment or parts.username or parts.password:
        raise ConfigurationError("LICODE_PUBLIC_ORIGIN must be an origin only, with no path, query or credentials.")
    if environment == "production" and parts.scheme != "https":
        raise ConfigurationError("LICODE_PUBLIC_ORIGIN must use https in production.")
    return f"{parts.scheme}://{parts.netloc}"


def parse_proxy(value: str | None) -> str | None:
    """The forward proxy the sign-in client reaches the provider through, for hosts with no direct route out."""
    if not value:
        return None
    parts = urlsplit(value)
    if parts.scheme != "http" or not parts.hostname or parts.port is None:
        raise ConfigurationError("LICODE_OUTBOUND_PROXY must be http://host:port.")
    if parts.path not in ("", "/") or parts.query or parts.fragment or parts.username or parts.password:
        raise ConfigurationError("LICODE_OUTBOUND_PROXY must be http://host:port, with no path or credentials.")
    return f"http://{parts.netloc}"


def metadata_url(environment: Environment, override: str | None) -> str:
    match environment:
        case "production" | "development":
            if override:
                raise ConfigurationError("LICODE_OIDC_METADATA_URL is accepted only in the test environment.")
            return GOOGLE_METADATA_URL
        case "test":
            return override or GOOGLE_METADATA_URL
        case _:
            assert_never(environment)


def parse_sign_in(environ: Mapping[str, str], environment: Environment, origin: str | None) -> SignIn | None:
    present = [name for name in SIGN_IN_VARIABLES if environ.get(name)]
    if not present and not environ.get("LICODE_OIDC_METADATA_URL"):
        return None
    missing = [name for name in SIGN_IN_VARIABLES if not environ.get(name)]
    if missing:
        raise ConfigurationError(f"Sign-in is partly configured. Missing: {', '.join(missing)}.")
    if origin is None:
        raise ConfigurationError("Sign-in needs LICODE_PUBLIC_ORIGIN to build its callback address.")
    secret = environ["LICODE_SESSION_SECRET"]
    if len(secret) < MINIMUM_SECRET_LENGTH:
        raise ConfigurationError(f"LICODE_SESSION_SECRET must be at least {MINIMUM_SECRET_LENGTH} characters.")
    return SignIn(
        client_id=environ["GOOGLE_CLIENT_ID"],
        client_secret=environ["GOOGLE_CLIENT_SECRET"],
        metadata_url=metadata_url(environment, environ.get("LICODE_OIDC_METADATA_URL")),
        session_secret=secret,
        public_origin=origin,
        outbound_proxy=parse_proxy(environ.get("LICODE_OUTBOUND_PROXY")),
    )


def parse_umami_website_id(value: str | None, origin: str | None) -> str | None:
    """Umami's id for this site, which turns analytics on. Its tracker needs the public origin to know where it runs."""
    if not value:
        return None
    try:
        website_id = str(UUID(value))
    except ValueError as invalid:
        raise ConfigurationError("LICODE_UMAMI_WEBSITE_ID must be the website's UUID from the Umami dashboard.") from invalid
    if origin is None:
        raise ConfigurationError("LICODE_UMAMI_WEBSITE_ID needs LICODE_PUBLIC_ORIGIN, so the tracker counts only this site.")
    return website_id


def load_config(environ: Mapping[str, str]) -> Config:
    environment = parse_environment(environ.get("LICODE_ENVIRONMENT"))
    origin = parse_origin(environ.get("LICODE_PUBLIC_ORIGIN"), environment)
    return Config(
        environment=environment,
        database_url=environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL,
        public_origin=origin,
        sign_in=parse_sign_in(environ, environment, origin),
        umami_website_id=parse_umami_website_id(environ.get("LICODE_UMAMI_WEBSITE_ID"), origin),
    )


CONFIG = load_config(os.environ)
