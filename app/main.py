from __future__ import annotations

import hmac
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.account_topics import owner_profile
from app.accounts import call_count
from app.auth import router as auth_router
from app.case_payloads import about_payload, all_journey_summaries, call_entries, home_journeys, language_payload
from app.case_reports import router as case_report_router
from app.case_routes import LearnerZone, router as case_router
from app.github_sign_in import router as github_router
from app.topic_routes import router as topic_router
from app.topics import tag_table
from app.language_pages import LanguageKey, language_pages
from app.monitoring import MONITORING_PATH, start_api_monitoring
from app.monitoring import router as monitoring_router
from app.config import CONFIG
from app.db import SessionLocal, engine
from app.identity import (
    AUTH_COOKIE_PATH,
    SESSION_COOKIE,
    Auth,
    Database,
    OwnerId,
    begin_request,
    csrf_token,
    now_utc,
)
from app.migrate import require_current
from app.interaction_routes import router as interaction_router
from app.crawl_files import case_feed, entity_tag, llms, names_tag, robots, sitemap
from app.page_document import PageDocuments
from app.search_copy import search_copy, site_page_title
from app.site_pages import SitePageKey, site_page_payload, site_pages
from app.case_progress import retire_stale_calls
from app.practice import journeys


BASE_DIR = Path(__file__).parent
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"
DOCUMENTS = PageDocuments(FRONTEND_DIST / "index.html", CONFIG)
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
OAUTH_COOKIE = "codecourt_oauth"
OAUTH_TRANSACTION_SECONDS = 600


@asynccontextmanager
async def lifespan(_: FastAPI):
    require_current(engine)
    tag_table()
    journeys()
    search_copy()
    site_pages()
    language_pages()
    with SessionLocal() as db:
        retire_stale_calls(db)
        db.commit()
    yield


if CONFIG.monitoring is not None:
    start_api_monitoring(CONFIG.monitoring)

app = FastAPI(title="CodeCourt", docs_url=None, redoc_url=None, lifespan=lifespan)
app.mount(
    "/assets",
    StaticFiles(directory=FRONTEND_DIST / "assets", check_dir=False),
    name="frontend-assets",
)
app.include_router(auth_router)
app.include_router(github_router)
app.include_router(topic_router)
app.include_router(monitoring_router)
app.include_router(interaction_router)
app.include_router(case_router)
app.include_router(case_report_router)


def forbidden(message: str) -> JSONResponse:
    return JSONResponse({"detail": {"code": "forbidden", "message": message}}, status_code=403)


def cross_site_refusal(request: Request) -> JSONResponse | None:
    """An unsafe API request must come from a CodeCourt page: the right origin and this credential's CSRF token.

    An error report changes nothing and may be sent before the page has its token, so it needs only the origin.
    """
    if request.method not in UNSAFE_METHODS or not request.url.path.startswith("/api/"):
        return None
    origin = request.headers.get("origin")
    if origin is not None and CONFIG.public_origin is not None and origin != CONFIG.public_origin:
        return forbidden("This request came from another site, so nothing was changed.")
    if request.url.path == MONITORING_PATH:
        return None
    token = request.cookies.get(SESSION_COOKIE)
    supplied = request.headers.get("x-csrf-token")
    if not token or not supplied or not hmac.compare_digest(supplied, csrf_token(token)):
        return forbidden("This page is out of date with your session. Reload it and try again.")
    return None


def finish(request: Request, response: Response) -> Response:
    for write in request.state.cookie_writes:
        if write.value is None:
            response.delete_cookie(
                write.name,
                path=write.path,
                secure=CONFIG.secure_cookies,
                httponly=True,
                samesite="lax",
            )
            continue
        response.set_cookie(
            write.name,
            write.value,
            max_age=write.max_age,
            path=write.path,
            secure=CONFIG.secure_cookies,
            httponly=True,
            samesite="lax",
        )
    auth = request.state.auth
    if isinstance(auth, Auth):
        response.headers["X-CodeCourt-Owner"] = auth.owner_ref
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Robots-Tag"] = "noindex"
    return response


@app.middleware("http")
async def identity(request: Request, call_next):
    if request.url.path.startswith("/assets/"):
        return await call_next(request)
    begin_request(request)
    refusal = cross_site_refusal(request)
    if refusal is not None:
        return finish(request, refusal)
    return finish(request, await call_next(request))


if CONFIG.sign_in is not None:
    app.add_middleware(
        SessionMiddleware,
        secret_key=CONFIG.sign_in.session_secret,
        session_cookie=OAUTH_COOKIE,
        max_age=OAUTH_TRANSACTION_SECONDS,
        path=AUTH_COOKIE_PATH,
        same_site="lax",
        https_only=CONFIG.secure_cookies,
    )


if CONFIG.served_hosts:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(CONFIG.served_hosts), www_redirect=False)


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def index(request: Request) -> Response:
    return DOCUMENTS.answer("/", request.url.query)


def public_origin() -> str:
    if CONFIG.public_origin is None:
        raise HTTPException(status_code=404, detail="Not found")
    return CONFIG.public_origin


@app.api_route("/robots.txt", methods=["GET", "HEAD"], include_in_schema=False)
def robots_file() -> PlainTextResponse:
    return PlainTextResponse(robots(CONFIG.public_origin))


@app.api_route("/sitemap.xml", methods=["GET", "HEAD"], include_in_schema=False)
def sitemap_file() -> Response:
    return Response(sitemap(public_origin()), media_type="application/xml")


@app.api_route("/llms.txt", methods=["GET", "HEAD"], include_in_schema=False)
def llms_file() -> PlainTextResponse:
    return PlainTextResponse(llms(public_origin()))


@app.api_route("/cases.atom", methods=["GET", "HEAD"], include_in_schema=False)
def feed_file(request: Request) -> Response:
    body = case_feed(public_origin())
    tag = entity_tag(body)
    if names_tag(request.headers.get("if-none-match"), tag):
        return Response(status_code=304, headers={"ETag": tag})
    return Response(body, media_type="application/atom+xml", headers={"ETag": tag})


@app.get("/api/health", include_in_schema=False)
def health(db: Database) -> dict[str, str]:
    """Answers once the database does, naming the release it serves, without recording a browser session for the probe."""
    db.execute(text("SELECT 1"))
    return {"status": "ok", "release": CONFIG.release}


@app.get("/api/home")
def home_payload(db: Database, owner_id: OwnerId, zone: LearnerZone):
    return {
        "call_count": call_count(db, owner_id),
        **home_journeys(db, owner_id, owner_profile(db, owner_id), zone, now_utc()),
    }


@app.get("/api/journeys")
def journeys_screen_payload(db: Database, owner_id: OwnerId, zone: LearnerZone):
    return {"journeys": all_journey_summaries(db, owner_id, zone, now_utc())}


@app.get("/api/about")
def about_screen_payload() -> dict[str, object]:
    return about_payload()


@app.get("/api/pages/{key}")
def site_page_screen_payload(key: SitePageKey) -> dict[str, object]:
    return site_page_payload(key, site_page_title(key))


@app.get("/api/languages/{key}")
def language_screen_payload(key: LanguageKey) -> dict[str, object]:
    return language_payload(key)


@app.get("/api/history")
def history_screen_payload(db: Database, owner_id: OwnerId):
    """Every call this owner kept, newest first."""
    return {"entries": sorted(call_entries(db, owner_id), key=lambda entry: str(entry["at"]), reverse=True)}


@app.get("/api/settings")
def settings_screen_payload(db: Database, owner_id: OwnerId):
    return {"calls": call_count(db, owner_id)}


@app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
def frontend(path: str, request: Request) -> Response:
    if path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not found")

    requested = (FRONTEND_DIST / path).resolve()
    if requested.is_relative_to(FRONTEND_DIST.resolve()) and requested.is_file() and requested != DOCUMENTS.index_file.resolve():
        return FileResponse(requested)

    return DOCUMENTS.answer(f"/{path}", request.url.query)
