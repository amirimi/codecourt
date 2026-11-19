from __future__ import annotations

import hmac
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.middleware.sessions import SessionMiddleware

from app.account_topics import owner_profile
from app.accounts import work_counts, work_of
from app.auth import router as auth_router
from app.case_payloads import all_journey_summaries, home_journeys
from app.case_reports import router as case_report_router
from app.case_routes import LearnerZone, router as case_router
from app.github_sign_in import router as github_router
from app.topic_routes import router as topic_router
from app.topics import tag_table
from app.monitoring import MONITORING_PATH, page_tags, start_api_monitoring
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
from app.activity import investigation_patterns, owner_investigations, started_summaries
from app.investigation_routes import router as investigation_router
from app.interaction_routes import router as interaction_router
from app.analytics import tracker_tag
from app.link_preview import card_for_path, head_tags
from app.case_progress import retire_stale_calls
from app.challenges import check_challenges
from app.practice import journeys
from app.runtime_routes import router as runtime_router


BASE_DIR = Path(__file__).parent
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
OAUTH_COOKIE = "licode_oauth"
OAUTH_TRANSACTION_SECONDS = 600


@asynccontextmanager
async def lifespan(_: FastAPI):
    require_current(engine)
    tag_table()
    check_challenges(journeys())
    with SessionLocal() as db:
        retire_stale_calls(db)
        db.commit()
    yield


if CONFIG.monitoring is not None:
    start_api_monitoring(CONFIG.monitoring)

app = FastAPI(title="LiCode", docs_url=None, redoc_url=None, lifespan=lifespan)
app.mount(
    "/assets",
    StaticFiles(directory=FRONTEND_DIST / "assets", check_dir=False),
    name="frontend-assets",
)
app.include_router(auth_router)
app.include_router(github_router)
app.include_router(topic_router)
app.include_router(monitoring_router)
app.include_router(investigation_router)
app.include_router(runtime_router)
app.include_router(interaction_router)
app.include_router(case_router)
app.include_router(case_report_router)


def forbidden(message: str) -> JSONResponse:
    return JSONResponse({"detail": {"code": "forbidden", "message": message}}, status_code=403)


def cross_site_refusal(request: Request) -> JSONResponse | None:
    """An unsafe API request must come from a LiCode page: the right origin and this credential's CSRF token.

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
        response.headers["X-LiCode-Owner"] = auth.owner_ref
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.middleware("http")
async def identity(request: Request, call_next):
    if request.url.path.startswith(("/assets/", "/runtime/")):
        return await call_next(request)
    begin_request(request)
    refusal = cross_site_refusal(request)
    if refusal is not None:
        return refusal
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


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def index():
    return frontend_document("/")


@app.get("/api/health", include_in_schema=False)
def health(db: Database) -> dict[str, str]:
    """Answers once the database does, without recording a browser session for the probe."""
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/api/home")
def home_payload(db: Database, owner_id: OwnerId, zone: LearnerZone):
    loaded = owner_investigations(db, owner_id)
    investigations = started_summaries(loaded)
    return {
        "continue": [summary for summary in investigations if summary["unfinished"]],
        "investigation_count": len(investigations),
        "call_count": work_of(db, owner_id).calls,
        **home_journeys(db, owner_id, owner_profile(db, owner_id), zone, now_utc()),
    }


@app.get("/api/journeys")
def journeys_screen_payload(db: Database, owner_id: OwnerId, zone: LearnerZone):
    return {"journeys": all_journey_summaries(db, owner_id, zone, now_utc())}


@app.get("/api/patterns")
def patterns_screen_payload(db: Database, owner_id: OwnerId):
    return {"investigation": investigation_patterns(owner_investigations(db, owner_id))}


@app.get("/api/settings")
def settings_screen_payload(db: Database, owner_id: OwnerId):
    return {"activity": work_counts(work_of(db, owner_id))}


def frontend_document(path: str) -> HTMLResponse:
    """The app's page, with the link preview card in its head for crawlers and, when configured, the analytics tracker
    and the monitoring settings."""
    index_file = FRONTEND_DIST / "index.html"
    if not index_file.is_file():
        raise HTTPException(
            status_code=503,
            detail="Frontend build is missing. Run `npm run build` in frontend/.",
        )
    tags = head_tags(card_for_path(path), path, CONFIG.public_origin)
    monitoring = page_tags(CONFIG.monitoring)
    if monitoring:
        tags = f"{tags}\n  {monitoring}"
    tracker = tracker_tag(CONFIG.umami_website_id, CONFIG.public_origin)
    page = index_file.read_text().replace("</head>", f"  {tags}\n  </head>", 1)
    return HTMLResponse(page.replace("</body>", f"  {tracker}\n  </body>", 1))


@app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
def frontend(path: str):
    if path.startswith(("api/", "runtime/")):
        raise HTTPException(status_code=404, detail="Not found")

    requested = (FRONTEND_DIST / path).resolve()
    if requested.is_relative_to(FRONTEND_DIST.resolve()) and requested.is_file():
        return FileResponse(requested)

    return frontend_document(f"/{path}")
