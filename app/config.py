"""Server configuration. This is the one module that reads the environment, once, when the process starts.

Production is the default. It accepts only Google and GitHub as sign-in providers and only an HTTPS public origin.
With no sign-in variables it serves guests only. With some of them missing or invalid it refuses to start, so a
half-configured server never signs anyone in. GitHub is optional and needs Google's sign-in, whose session secret
protects both flows.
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
GITHUB_VARIABLES = ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET")
GITHUB_WEB_BASE = "https://github.com"
GITHUB_API_BASE = "https://api.github.com"
DEFAULT_RELEASE = "dev"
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
class GitHub:
    """A GitHub OAuth app. The browser meets `web_base` and the server calls `token_base` and `api_base`."""

    client_id: str
    client_secret: str
    web_base: str
    token_base: str
    api_base: str
    public_origin: str
    outbound_proxy: str | None

    @property
    def authorize_url(self) -> str:
        return f"{self.web_base}/login/oauth/authorize"

    @property
    def token_url(self) -> str:
        return f"{self.token_base}/login/oauth/access_token"

    @property
    def callback_url(self) -> str:
        return f"{self.public_origin}/api/auth/github/callback"


@dataclass(frozen=True)
class Dsn:
    """A Sentry DSN: where a project's events go and the public key that names the project."""

    raw: str
    public_key: str
    host: str
    project_id: str

    @property
    def envelope_url(self) -> str:
        return f"https://{self.host}/api/{self.project_id}/envelope/"


@dataclass(frozen=True)
class Monitoring:
    """Sentry for crash and error reports: the API's project, the page's project, and the release they report."""

    api_dsn: Dsn
    web_dsn: Dsn
    release: str
    environment: Environment
    outbound_proxy: str | None


@dataclass(frozen=True)
class Config:
    environment: Environment
    database_url: str
    public_origin: str | None
    sign_in: SignIn | None
    github: GitHub | None
    umami_website_id: str | None
    monitoring: Monitoring | None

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
    """The forward proxy that sign-in and monitoring reach the internet through, for hosts with no direct route out."""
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


def github_bases(environment: Environment, environ: Mapping[str, str]) -> tuple[str, str, str]:
    """GitHub's web, token and API bases. Only the test environment may point them at a stand-in."""
    public = environ.get("LICODE_GITHUB_PUBLIC_BASE")
    internal = environ.get("LICODE_GITHUB_INTERNAL_BASE")
    match environment:
        case "production" | "development":
            if public or internal:
                raise ConfigurationError("The LICODE_GITHUB_*_BASE overrides are accepted only in the test environment.")
            return GITHUB_WEB_BASE, GITHUB_WEB_BASE, GITHUB_API_BASE
        case "test":
            if not public or not internal:
                return GITHUB_WEB_BASE, GITHUB_WEB_BASE, GITHUB_API_BASE
            return public, internal, internal
        case _:
            assert_never(environment)


def parse_github(environ: Mapping[str, str], environment: Environment, sign_in: SignIn | None) -> GitHub | None:
    present = [name for name in GITHUB_VARIABLES if environ.get(name)]
    if not present:
        return None
    missing = [name for name in GITHUB_VARIABLES if not environ.get(name)]
    if missing:
        raise ConfigurationError(f"GitHub sign-in is partly configured. Missing: {', '.join(missing)}.")
    if sign_in is None:
        raise ConfigurationError("GitHub sign-in needs Google sign-in configured, because both share its session secret.")
    web_base, token_base, api_base = github_bases(environment, environ)
    return GitHub(
        client_id=environ["GITHUB_CLIENT_ID"],
        client_secret=environ["GITHUB_CLIENT_SECRET"],
        web_base=web_base,
        token_base=token_base,
        api_base=api_base,
        public_origin=sign_in.public_origin,
        outbound_proxy=sign_in.outbound_proxy,
    )


def parse_dsn(name: str, value: str) -> Dsn:
    parts = urlsplit(value)
    project_id = parts.path.strip("/")
    valid = (
        parts.scheme == "https"
        and parts.hostname is not None
        and bool(parts.username)
        and parts.password is None
        and parts.port is None
        and project_id.isdigit()
        and not parts.query
    )
    if not valid:
        raise ConfigurationError(f"{name} must be a Sentry DSN such as https://key@o1.ingest.de.sentry.io/2.")
    return Dsn(raw=value, public_key=str(parts.username), host=str(parts.hostname), project_id=project_id)


def parse_monitoring(environ: Mapping[str, str], environment: Environment) -> Monitoring | None:
    """Both Sentry projects or neither, so the API and the page never report to different setups."""
    api = environ.get("LICODE_API_DSN")
    web = environ.get("LICODE_WEB_DSN")
    if not api and not web:
        return None
    if not api or not web:
        raise ConfigurationError("Monitoring is partly configured. Set both LICODE_API_DSN and LICODE_WEB_DSN.")
    api_dsn = parse_dsn("LICODE_API_DSN", api)
    web_dsn = parse_dsn("LICODE_WEB_DSN", web)
    if api_dsn.project_id == web_dsn.project_id:
        raise ConfigurationError("LICODE_API_DSN and LICODE_WEB_DSN must name two different Sentry projects.")
    return Monitoring(
        api_dsn=api_dsn,
        web_dsn=web_dsn,
        release=environ.get("LICODE_RELEASE") or DEFAULT_RELEASE,
        environment=environment,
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
    sign_in = parse_sign_in(environ, environment, origin)
    return Config(
        environment=environment,
        database_url=environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL,
        public_origin=origin,
        sign_in=sign_in,
        github=parse_github(environ, environment, sign_in),
        umami_website_id=parse_umami_website_id(environ.get("LICODE_UMAMI_WEBSITE_ID"), origin),
        monitoring=parse_monitoring(environ, environment),
    )


CONFIG = load_config(os.environ)
