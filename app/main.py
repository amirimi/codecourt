from __future__ import annotations

import hmac
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.auth import router as auth_router
from app.case_reports import report_on, report_payload
from app.case_reports import router as case_report_router
from app.github_sign_in import router as github_router
from app.monitoring import MONITORING_PATH, page_tags, start_api_monitoring
from app.monitoring import router as monitoring_router
from app.config import CONFIG
from app.db import (
    Carry,
    Item,
    Judgment,
    Owner,
    SessionLocal,
    engine,
)
from app.filtering import ReviewScope, facet_groups, matching_items, selected_filters, stack_filter
from app.identity import (
    AUTH_COOKIE_PATH,
    AccountAuth,
    HOME_PATH,
    SESSION_COOKIE,
    Auth,
    Database,
    OwnerId,
    begin_request,
    csrf_token,
    now_utc,
)
from app.migrate import require_current
from app.activity import (
    case_entries,
    investigation_patterns,
    practice_in_progress,
    owner_investigations,
    started_summaries,
)
from app.cases import authored_cases
from app.investigation_routes import motif_names, router as investigation_router
from app.interaction_routes import router as interaction_router
from app.analytics import tracker_tag
from app.link_preview import card_for_path, head_tags
from app.track_payloads import all_track_summaries, home_tracks
from app.track_routes import LearnerZone, router as track_router
from app.tracks import tracks
from app.runtime_routes import router as runtime_router
from app.manifest import match_dependencies, parse_manifest
from app.patches import cited_line_keys, excerpt, patch_summary
from app.payloads import (
    carry_payload,
    case_introduction,
    diagnosis_payload,
    judgment_payload,
    motif_payload,
    review_card_payload,
    review_item_payload,
    scope_payload,
)
from app.review import CARRY_OUTCOME_LABELS, CONFIDENCE_LABELS
from app.seed import seed_fixture
from app.stats import (
    aggregate_for_item,
    judged_item_ids,
    latest_carry,
    motif_history,
    patterns_summary,
    response_counts,
)


BASE_DIR = Path(__file__).parent
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
OAUTH_COOKIE = "licode_oauth"
OAUTH_TRANSACTION_SECONDS = 600


@asynccontextmanager
async def lifespan(_: FastAPI):
    require_current(engine)
    tracks()
    with SessionLocal() as db:
        seed_fixture(db)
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
app.include_router(monitoring_router)
app.include_router(investigation_router)
app.include_router(runtime_router)
app.include_router(interaction_router)
app.include_router(track_router)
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


def find_item(db: Session, slug: str) -> Item:
    item = db.scalar(select(Item).where(Item.slug == slug))
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


def find_judgment(db: Session, owner_id: str, item_id: int) -> Judgment | None:
    return db.scalar(
        select(Judgment).where(
            Judgment.owner_id == owner_id,
            Judgment.item_id == item_id,
        )
    )


def the_owner(db: Session, owner_id: str) -> Owner:
    owner = db.get(Owner, owner_id)
    assert owner is not None, "An authenticated credential names an existing owner."
    return owner


def require_judgment(db: Session, owner_id: str, item: Item, item_url: str, action: str) -> Judgment:
    judgment = find_judgment(db, owner_id, item.id)
    if judgment is None:
        raise HTTPException(
            status_code=409,
            detail={"message": action, "item_url": item_url},
        )
    return judgment


def remember_resume(db: Session, owner_id: str, path: str) -> None:
    the_owner(db, owner_id).resume_path = path
    db.commit()


def items_and_scope(db: Session, request: Request, owner_id: str) -> tuple[list[Item], ReviewScope, list[Item]]:
    items = list(db.scalars(select(Item).order_by(Item.sort_order)))
    owner = the_owner(db, owner_id)
    stack_available = bool(owner.direct_dependencies)
    stack_packages = owner.matched_packages
    scope = ReviewScope.from_query(request.query_params).normalized(
        items,
        stack_available=stack_available,
    )
    return items, scope, list(matching_items(items, scope, stack_packages))


def next_unjudged_item(
    db: Session,
    owner_id: str,
    current: Item,
    candidates: list[Item],
) -> Item | None:
    judged = judged_item_ids(db, owner_id)
    remaining = [item for item in candidates if item.id not in judged]
    return next((item for item in remaining if item.sort_order > current.sort_order), None) or (
        remaining[0] if remaining else None
    )


def related_cases(motif_key: str) -> list[dict[str, str]]:
    """Authored cases that ask the same reviewer question as a historical motif."""
    return [
        {"key": case.key, "title": case.title, "provenance": case.provenance_label, "url": f"/investigate/{case.key}"}
        for case in authored_cases()
        if case.motif_key == motif_key
    ]


def specimen_payload(item: Item) -> dict[str, object]:
    """The opening of the featured change, exactly as its case page shows it before a call."""
    return {
        "slug": item.slug,
        "introduction": case_introduction(item),
        **excerpt(item.files),
    }


def item_reference(item: Item | None) -> dict[str, str] | None:
    if item is None:
        return None
    return {"slug": item.slug, "repository": item.repository, "title": item.title}


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def index(db: Database):
    return frontend_document(db, "/")


@app.get("/api/health", include_in_schema=False)
def health(db: Database) -> dict[str, str]:
    """Answers once the database does, without recording a browser session for the probe."""
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/api/home")
def home_payload(db: Database, owner_id: OwnerId, zone: LearnerZone):
    items = list(db.scalars(select(Item).order_by(Item.sort_order)))
    judged = judged_item_ids(db, owner_id)
    counts = response_counts(db)
    unjudged = [item for item in items if item.id not in judged]
    waiting_item = next((item for item in unjudged if item.featured), None) or next(iter(unjudged), None)
    carry = latest_carry(db, owner_id)
    loaded = owner_investigations(db, owner_id)
    investigations = started_summaries(loaded)
    unfinished: list[dict[str, object]] = [summary for summary in investigations if summary["unfinished"]]
    practice = practice_in_progress(db, owner_id)
    if practice is not None:
        unfinished.append(practice)
    waiting = None
    specimen = None
    if waiting_item is not None:
        waiting = review_card_payload(waiting_item, False)
        specimen = specimen_payload(waiting_item)
    return {
        "specimen": specimen,
        "continue": unfinished,
        "practice": {
            "waiting": waiting,
            "remaining_count": len(unjudged),
            "item_count": len(items),
            "reviewed_count": len(items) - len(unjudged),
            "response_count": sum(counts.values()),
            "archive_url": "/archive",
        },
        "investigate": case_entries(loaded, motif_names(db)),
        "kept_count": sum(len(summary["kept"]) for summary in investigations),
        "investigation_count": len(investigations),
        "last_carry": carry_payload(carry),
        **home_tracks(db, owner_id, zone, now_utc()),
    }


@app.get("/api/items/{slug}")
def item_screen_payload(request: Request, slug: str, db: Database, owner_id: OwnerId):
    item = find_item(db, slug)
    _, scope, scoped_items = items_and_scope(db, request, owner_id)
    judgment = find_judgment(db, owner_id, item.id)
    browser = the_owner(db, owner_id)
    show_shortcut_hint = not browser.shortcut_hint_seen and judgment is None
    if show_shortcut_hint:
        browser.shortcut_hint_seen = True
    browser.resume_path = scope.url(f"/items/{slug}")
    db.commit()
    return {
        "item": review_item_payload(item),
        "judgment": judgment_payload(judgment) if judgment else None,
        "show_shortcut_hint": show_shortcut_hint,
        "outcome_url": f"/api/items/{slug}/reveal",
        "confidence_labels": CONFIDENCE_LABELS,
        "scope": scope_payload(scope, scoped_items),
    }


@app.get("/api/items/{slug}/reveal")
def reveal_screen_payload(request: Request, slug: str, db: Database, owner_id: OwnerId):
    item = find_item(db, slug)
    _, scope, scoped_items = items_and_scope(db, request, owner_id)
    judgment = require_judgment(
        db,
        owner_id,
        item,
        scope.url(f"/items/{slug}"),
        "Make a judgment before viewing the outcome.",
    )
    remember_resume(db, owner_id, scope.url(f"/items/{slug}"))
    next_item = next_unjudged_item(db, owner_id, item, scoped_items)
    browser = the_owner(db, owner_id)
    completed_items = db.scalar(
        select(func.count()).select_from(Judgment).where(Judgment.owner_id == owner_id)
    )
    show_manifest_prompt = (
        completed_items >= 2
        and not browser.direct_dependencies
        and not browser.manifest_prompt_dismissed
    )
    return {
        "item": {
            "slug": item.slug,
            "repository": item.repository,
            "title": item.title,
            "classification": item.classification,
            "outcome": item.outcome,
            "motif": motif_payload(item.motif),
            "difficulty_tier": item.difficulty_tier,
            "explanation": item.explanation,
            "commit_url": item.commit_url,
            "provenance_label": item.provenance_label,
            "outcome_url": item.outcome_url,
            "outcome_link_label": item.outcome_link_label,
            "comparison_note": item.comparison_note,
            "correction": item.correction,
            "argument_for": item.argument_for,
            "argument_against": item.argument_against,
            "language": item.language,
            "silence": item.silence,
            "context_cards": [{"key": card["key"], "label": card["label"]} for card in item.context_cards],
            **patch_summary(item.files),
        },
        "related_cases": related_cases(item.motif_key),
        "judgment": judgment_payload(judgment),
        "diagnosis": diagnosis_payload(item, judgment),
        "report": report_payload(report_on(db, judgment)),
        "motif_history": motif_history(db, owner_id, item.motif_key),
        "stats": aggregate_for_item(db, item.id),
        "carry_url": scope.url(f"/items/{slug}/carry"),
        "next_item": item_reference(next_item),
        "next_url": scope.url(f"/items/{next_item.slug}") if next_item else scope.url("/archive"),
        "show_manifest_prompt": show_manifest_prompt,
        "completed_items": completed_items,
        "scope": scope_payload(scope, scoped_items),
    }


@app.get("/api/items/{slug}/carry")
def carry_screen_payload(request: Request, slug: str, db: Database, owner_id: OwnerId):
    item = find_item(db, slug)
    _, scope, scoped_items = items_and_scope(db, request, owner_id)
    require_judgment(
        db,
        owner_id,
        item,
        scope.url(f"/items/{slug}"),
        "Make a judgment before carrying the motif.",
    )
    next_item = next_unjudged_item(db, owner_id, item, scoped_items)
    carry = db.scalar(
        select(Carry).where(Carry.owner_id == owner_id, Carry.motif_key == item.motif_key)
    )
    remember_resume(
        db,
        owner_id,
        HOME_PATH if carry else scope.url(f"/items/{slug}/carry"),
    )
    return {
        "item": {"slug": item.slug, "repository": item.repository, "title": item.title},
        "motif": motif_payload(item.motif),
        "related_cases": related_cases(item.motif_key),
        "carry": carry_payload(carry),
        "outcome_labels": CARRY_OUTCOME_LABELS,
        "next_item": item_reference(next_item),
        "next_url": (
            scope.url(f"/items/{next_item.slug}") if next_item else scope.url("/archive")
        ),
        "scope": scope_payload(scope, scoped_items),
    }


@app.get("/api/archive")
def archive_screen_payload(request: Request, db: Database, owner_id: OwnerId, zone: LearnerZone):
    all_items, scope, items = items_and_scope(db, request, owner_id)
    browser = the_owner(db, owner_id)
    judged = judged_item_ids(db, owner_id)
    counts = response_counts(db)
    start_item = next((item for item in items if item.id not in judged), None)
    return {
        "items": [
            {
                **review_card_payload(item, item.id in judged),
                "motif": item.motif.name,
                "url": scope.url(f"/items/{item.slug}"),
            }
            for item in items
        ],
        "item_count": len(items),
        "reviewed_count": sum(item.id in judged for item in items),
        "response_count": sum(counts.get(item.id, 0) for item in items),
        "facets": facet_groups(all_items, scope, stack_packages=browser.matched_packages),
        "stack_filter": (
            stack_filter(all_items, scope, browser.matched_packages)
            if browser.direct_dependencies
            else None
        ),
        "active_filters": selected_filters(scope),
        "scope": scope_payload(scope, items),
        "start_url": scope.url(f"/items/{start_item.slug}") if start_item else None,
        "reviewed_all": bool(items) and start_item is None,
        "tracks": all_track_summaries(db, owner_id, zone, now_utc()),
    }


@app.get("/api/patterns")
def patterns_screen_payload(db: Database, owner_id: OwnerId):
    return {
        **patterns_summary(db, owner_id),
        "investigation": investigation_patterns(owner_investigations(db, owner_id)),
    }


def stack_payload(db: Session, browser: Owner) -> dict[str, object]:
    item_count = sum(
        bool(set(item.package_names).intersection(browser.matched_packages))
        for item in db.scalars(select(Item).order_by(Item.sort_order))
    )
    return {
        "configured": bool(browser.direct_dependencies),
        "dependencies": browser.direct_dependencies,
        "dependency_count": len(browser.direct_dependencies),
        "matched_packages": browser.matched_packages,
        "matched_package_count": len(browser.matched_packages),
        "item_count": item_count,
        "run_url": "/archive?stack=1",
    }


@app.get("/api/settings")
def settings_screen_payload(db: Database, owner_id: OwnerId):
    browser = the_owner(db, owner_id)
    investigations = started_summaries(owner_investigations(db, owner_id))
    return {
        "stack": stack_payload(db, browser),
        "activity": {
            "practice_calls": len(judged_item_ids(db, owner_id)),
            "investigations": len(investigations),
            "kept_checks": sum(len(summary["kept"]) for summary in investigations),
        },
    }


class CitedLine(BaseModel):
    path: str = Field(max_length=240)
    side: Literal["old", "new"]
    line: int = Field(ge=1)


class JudgmentPayload(BaseModel):
    decision: Literal["merge", "request_changes", "need_context"]
    reason: str | None = Field(default=None, max_length=600)
    confidence: int | None = Field(default=None, ge=1, le=5)
    time_to_judgment_ms: int = Field(ge=0, le=3_600_000)
    findings_read: bool = False
    opened_contexts: list[str] = Field(default_factory=list, max_length=6)
    selected_lines: list[CitedLine] = Field(default_factory=list, max_length=40)


class CarryPayload(BaseModel):
    outcome: Literal["found", "looked_nothing", "not_now"]


class ManifestPayload(BaseModel):
    manifest: str = Field(min_length=1, max_length=100_000)


@app.get("/api/items/{slug}/context/{context_key}")
def item_context(slug: str, context_key: str, db: Database):
    item = find_item(db, slug)
    card = next((card for card in item.context_cards if card["key"] == context_key), None)
    if card is None:
        raise HTTPException(status_code=404, detail="Context card not found")
    return {name: card[name] for name in ("key", "label", "path", "language", "from_line", "lines_url", "source")}


def citations_within(item: Item, cited: list[CitedLine]) -> list[dict[str, object]]:
    if not cited:
        return []
    allowed = cited_line_keys(item.files)
    unique = dict.fromkeys((line.path, line.side, line.line) for line in cited)
    for key in unique:
        if key not in allowed:
            raise HTTPException(status_code=422, detail="Cited line is not part of this diff")
    return [{"path": path, "side": side, "line": line} for path, side, line in unique]


@app.post("/api/items/{slug}/judgments")
def create_judgment(
    request: Request,
    slug: str,
    payload: JudgmentPayload,
    db: Database,
    auth: AccountAuth,
):
    """Record the prepared answer, reason and confidence together. Only an account can submit."""
    owner_id = auth.owner_id
    item = find_item(db, slug)
    _, scope, _ = items_and_scope(db, request, owner_id)
    item_url = scope.url(f"/items/{slug}")
    existing = find_judgment(db, owner_id, item.id)
    if existing is not None:
        return JSONResponse({"detail": "Judgment is already locked", "item_url": item_url}, status_code=409)

    allowed_contexts = {card["key"] for card in item.context_cards}
    opened_contexts = list(dict.fromkeys(payload.opened_contexts))
    if not set(opened_contexts) <= allowed_contexts:
        raise HTTPException(status_code=422, detail="Unknown context card")

    reason = None
    if payload.reason and payload.reason.strip():
        reason = payload.reason.strip()
    judgment = Judgment(
        id=str(uuid4()),
        owner_id=owner_id,
        item_id=item.id,
        decision=payload.decision,
        reason=reason,
        confidence=payload.confidence,
        findings_read=payload.findings_read,
        time_to_judgment_ms=payload.time_to_judgment_ms,
        opened_contexts=opened_contexts,
        selected_lines=citations_within(item, payload.selected_lines),
        created_at=datetime.now(timezone.utc),
    )
    db.add(judgment)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return JSONResponse({"detail": "Judgment is already locked", "item_url": item_url}, status_code=409)
    remember_resume(db, owner_id, item_url)
    return {"judgment_id": judgment.id, "outcome_url": f"/api/items/{slug}/reveal"}


@app.post("/api/items/{slug}/carry")
def record_carry(
    request: Request,
    slug: str,
    payload: CarryPayload,
    db: Database,
    owner_id: OwnerId,
):
    item = find_item(db, slug)
    _, scope, scoped_items = items_and_scope(db, request, owner_id)
    require_judgment(
        db,
        owner_id,
        item,
        scope.url(f"/items/{slug}"),
        "Make a judgment before carrying the motif.",
    )
    now = datetime.now(timezone.utc)
    statement = insert(Carry).values(
        id=str(uuid4()),
        owner_id=owner_id,
        item_id=item.id,
        motif_key=item.motif_key,
        outcome=payload.outcome,
        created_at=now,
    )
    db.execute(
        statement.on_conflict_do_update(
            index_elements=[Carry.owner_id, Carry.motif_key],
            set_={"outcome": payload.outcome, "item_id": item.id, "created_at": now},
        )
    )
    db.commit()
    next_item = next_unjudged_item(db, owner_id, item, scoped_items)
    next_url = scope.url(f"/items/{next_item.slug}") if next_item else scope.url("/archive")
    remember_resume(db, owner_id, HOME_PATH)
    return {
        "outcome": payload.outcome,
        "outcome_label": CARRY_OUTCOME_LABELS[payload.outcome],
        "next_url": next_url,
    }


@app.get("/api/items/{slug}/stats")
def item_stats(slug: str, db: Database):
    item = find_item(db, slug)
    return {"item": item.slug, **aggregate_for_item(db, item.id)}


@app.post("/api/manifest")
def save_manifest(payload: ManifestPayload, db: Database, owner_id: OwnerId):
    dependencies = parse_manifest(payload.manifest)
    if not dependencies:
        raise HTTPException(
            status_code=422,
            detail="No direct dependencies were found. Paste a go.mod or requirements.txt.",
        )

    items = list(db.scalars(select(Item).order_by(Item.sort_order)))
    matched_packages, matching = match_dependencies(items, dependencies)
    browser = the_owner(db, owner_id)
    browser.direct_dependencies = dependencies
    browser.matched_packages = matched_packages
    browser.manifest_prompt_dismissed = True
    db.commit()
    return {
        "dependency_count": len(dependencies),
        "matched_package_count": len(matched_packages),
        "matched_packages": matched_packages,
        "item_count": len(matching),
        "run_url": "/archive?stack=1",
    }


@app.post("/api/manifest/dismiss")
def dismiss_manifest_prompt(db: Database, owner_id: OwnerId):
    browser = the_owner(db, owner_id)
    browser.manifest_prompt_dismissed = True
    db.commit()
    return {"dismissed": True}


@app.delete("/api/manifest")
def clear_manifest(db: Database, owner_id: OwnerId):
    browser = the_owner(db, owner_id)
    browser.direct_dependencies = []
    browser.matched_packages = []
    browser.manifest_prompt_dismissed = True
    db.commit()
    return {"cleared": True}


def frontend_document(db: Session, path: str) -> HTMLResponse:
    """The app's page, with the link preview card in its head for crawlers and, when configured, the analytics tracker
    and the monitoring settings."""
    index_file = FRONTEND_DIST / "index.html"
    if not index_file.is_file():
        raise HTTPException(
            status_code=503,
            detail="Frontend build is missing. Run `npm run build` in frontend/.",
        )
    tags = head_tags(card_for_path(db, path), path, CONFIG.public_origin)
    monitoring = page_tags(CONFIG.monitoring)
    if monitoring:
        tags = f"{tags}\n  {monitoring}"
    tracker = tracker_tag(CONFIG.umami_website_id, CONFIG.public_origin)
    page = index_file.read_text().replace("</head>", f"  {tags}\n  </head>", 1)
    return HTMLResponse(page.replace("</body>", f"  {tracker}\n  </body>", 1))


@app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
def frontend(path: str, db: Database):
    if path.startswith(("api/", "runtime/")):
        raise HTTPException(status_code=404, detail="Not found")

    requested = (FRONTEND_DIST / path).resolve()
    if requested.is_relative_to(FRONTEND_DIST.resolve()) and requested.is_file():
        return FileResponse(requested)

    return frontend_document(db, f"/{path}")
