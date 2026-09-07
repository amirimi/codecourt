from __future__ import annotations

import re
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import BrowserSession, Item, Judgment, SessionLocal, create_schema_with_retry, get_db
from app.diffview import CitedLineKey, build_files, cited_line_keys
from app.filtering import (
    ReviewScope,
    facet_groups,
    matching_items,
    selected_filters,
    stack_filter,
)
from app.seed import seed_items


BASE_DIR = Path(__file__).parent
COOKIE_NAME = "licode_session"
DECISIONS = ("merge", "request_changes", "need_context")
DECISION_LABELS = {
    "merge": "Merge",
    "request_changes": "Request changes",
    "need_context": "Need more context",
}


@asynccontextmanager
async def lifespan(_: FastAPI):
    create_schema_with_retry()
    with SessionLocal() as db:
        seed_items(db)
    yield


app = FastAPI(title="Licode", docs_url=None, redoc_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def valid_session_id(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(UUID(value))
    except ValueError:
        return None


@app.middleware("http")
async def anonymous_identity(request: Request, call_next):
    if request.url.path.startswith("/static/"):
        return await call_next(request)

    supplied = valid_session_id(request.cookies.get(COOKIE_NAME))
    request.state.session_id = supplied or str(uuid4())
    response = await call_next(request)
    if supplied is None:
        response.set_cookie(
            COOKIE_NAME,
            request.state.session_id,
            max_age=60 * 60 * 24 * 365,
            httponly=True,
            samesite="lax",
        )
    return response


def browser_session(request: Request, db: Annotated[Session, Depends(get_db)]) -> str:
    session_id = request.state.session_id
    now = datetime.now(timezone.utc)
    statement = insert(BrowserSession).values(
        id=session_id,
        created_at=now,
        last_seen_at=now,
        direct_dependencies=[],
        matched_packages=[],
        manifest_prompt_dismissed=False,
        resume_path="/weekly",
        shortcut_hint_seen=False,
    )
    db.execute(
        statement.on_conflict_do_update(
            index_elements=[BrowserSession.id],
            set_={"last_seen_at": now},
        )
    )
    db.commit()
    return session_id


Identity = Annotated[str, Depends(browser_session)]
Database = Annotated[Session, Depends(get_db)]


def find_item(db: Session, slug: str) -> Item:
    item = db.scalar(select(Item).where(Item.slug == slug))
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


def find_judgment(db: Session, session_id: str, item_id: int) -> Judgment | None:
    return db.scalar(
        select(Judgment).where(
            Judgment.session_id == session_id,
            Judgment.item_id == item_id,
        )
    )


def remember_resume(db: Session, session_id: str, path: str) -> None:
    browser = db.get(BrowserSession, session_id)
    browser.resume_path = path
    db.commit()


def items_and_scope(db: Session, request: Request) -> tuple[list[Item], ReviewScope, list[Item]]:
    items = list(db.scalars(select(Item).order_by(Item.sort_order)))
    browser = db.get(BrowserSession, request.state.session_id)
    stack_available = bool(browser and browser.direct_dependencies)
    stack_packages = browser.matched_packages if browser else []
    scope = ReviewScope.from_query(request.query_params).normalized(
        items,
        stack_available=stack_available,
    )
    return items, scope, list(matching_items(items, scope, stack_packages))


def next_unjudged_item(
    db: Session,
    session_id: str,
    current: Item,
    candidates: list[Item],
) -> Item | None:
    judged_item_ids = set(
        db.scalars(select(Judgment.item_id).where(Judgment.session_id == session_id))
    )
    remaining = [item for item in candidates if item.id not in judged_item_ids]
    return next((item for item in remaining if item.sort_order > current.sort_order), None) or (
        remaining[0] if remaining else None
    )


def scope_template_context(scope: ReviewScope, scoped_items: list[Item]) -> dict[str, object]:
    return {
        "run_query": scope.query_string,
        "scope_active": scope.active,
        "scope_item_count": len(scoped_items),
        "archive_url": scope.url("/archive"),
    }


def stored_line_keys(judgment: Judgment | None) -> set[CitedLineKey]:
    if judgment is None:
        return set()
    return {
        (entry["path"], entry["side"], entry["line"]) for entry in judgment.selected_lines
    }


def aggregate_for_item(db: Session, item_id: int) -> dict:
    rows = db.execute(
        select(Judgment.decision, func.count(Judgment.id))
        .where(Judgment.item_id == item_id)
        .group_by(Judgment.decision)
    ).all()
    counts = {decision: 0 for decision in DECISIONS}
    counts.update({decision: count for decision, count in rows})
    total = sum(counts.values())
    enough_responses = total >= 5
    percentages = {
        decision: round((count / total) * 100) if enough_responses else None
        for decision, count in counts.items()
    }
    return {
        "response_count": total,
        "enough_responses": enough_responses,
        "counts": counts,
        "percentages": percentages,
        "labels": DECISION_LABELS,
    }


@app.get("/", include_in_schema=False)
def index(db: Database, session_id: Identity) -> RedirectResponse:
    browser = db.get(BrowserSession, session_id)
    return RedirectResponse(browser.resume_path or "/weekly", status_code=307)


@app.get("/weekly", response_class=HTMLResponse)
def weekly(request: Request, db: Database, _: Identity):
    item = db.scalar(select(Item).where(Item.featured.is_(True)))
    diff_files = build_files(item.files)
    return templates.TemplateResponse(
        request,
        "weekly.html",
        {
            "item": item,
            "diff_files": diff_files,
            "diff_added": sum(diff_file.added for diff_file in diff_files),
            "diff_removed": sum(diff_file.removed for diff_file in diff_files),
            "screen": "weekly",
        },
    )


@app.get("/items/{slug}", response_class=HTMLResponse)
def item_screen(request: Request, slug: str, db: Database, session_id: Identity):
    item = find_item(db, slug)
    _, scope, scoped_items = items_and_scope(db, request)
    judgment = find_judgment(db, session_id, item.id)
    browser = db.get(BrowserSession, session_id)
    show_shortcut_hint = not browser.shortcut_hint_seen and judgment is None
    if show_shortcut_hint:
        browser.shortcut_hint_seen = True
    browser.resume_path = scope.url(
        f"/items/{slug}/reveal" if judgment else f"/items/{slug}"
    )
    db.commit()
    diff_files = build_files(item.files)
    return templates.TemplateResponse(
        request,
        "item.html",
        {
            "item": item,
            "judgment": judgment,
            "show_shortcut_hint": show_shortcut_hint,
            "diff_files": diff_files,
            "diff_added": sum(diff_file.added for diff_file in diff_files),
            "diff_removed": sum(diff_file.removed for diff_file in diff_files),
            "cited_lines": stored_line_keys(judgment),
            "reveal_url": scope.url(f"/items/{slug}/reveal"),
            "screen": "item",
            **scope_template_context(scope, scoped_items),
        },
    )


@app.get("/items/{slug}/why", response_class=HTMLResponse)
def reflection_screen(request: Request, slug: str, db: Database, session_id: Identity):
    item = find_item(db, slug)
    _, scope, scoped_items = items_and_scope(db, request)
    judgment = find_judgment(db, session_id, item.id)
    if judgment is None:
        return RedirectResponse(scope.url(f"/items/{slug}"), status_code=303)
    remember_resume(db, session_id, scope.url(f"/items/{slug}/why"))
    return templates.TemplateResponse(
        request,
        "reflection.html",
        {
            "item": item,
            "judgment": judgment,
            "screen": "reflection",
            **scope_template_context(scope, scoped_items),
        },
    )


@app.get("/items/{slug}/reveal", response_class=HTMLResponse)
def reveal_screen(request: Request, slug: str, db: Database, session_id: Identity):
    item = find_item(db, slug)
    _, scope, scoped_items = items_and_scope(db, request)
    judgment = find_judgment(db, session_id, item.id)
    if judgment is None:
        return RedirectResponse(scope.url(f"/items/{slug}"), status_code=303)
    remember_resume(db, session_id, scope.url(f"/items/{slug}/reveal"))
    next_item = next_unjudged_item(db, session_id, item, scoped_items)
    browser = db.get(BrowserSession, session_id)
    completed_items = db.scalar(
        select(func.count()).select_from(Judgment).where(Judgment.session_id == session_id)
    )
    show_manifest_prompt = (
        completed_items >= 2
        and not browser.direct_dependencies
        and not browser.manifest_prompt_dismissed
    )
    template = "clean_reveal.html" if item.classification == "clean" else "reveal.html"
    return templates.TemplateResponse(
        request,
        template,
        {
            "item": item,
            "judgment": judgment,
            "stats": aggregate_for_item(db, item.id),
            "decision_label": DECISION_LABELS[judgment.decision],
            "next_item": next_item,
            "next_url": scope.url(f"/items/{next_item.slug}") if next_item else scope.url("/archive"),
            "show_manifest_prompt": show_manifest_prompt,
            "screen": "clean_reveal" if item.classification == "clean" else "reveal",
            **scope_template_context(scope, scoped_items),
        },
    )


@app.get("/archive", response_class=HTMLResponse)
def archive_screen(
    request: Request,
    db: Database,
    session_id: Identity,
):
    all_items, scope, items = items_and_scope(db, request)
    browser = db.get(BrowserSession, session_id)
    grouped = defaultdict(list)
    for item in items:
        grouped[item.motif].append(item)
    judged_item_ids = set(
        db.scalars(select(Judgment.item_id).where(Judgment.session_id == session_id))
    )
    start_item = next((item for item in items if item.id not in judged_item_ids), None)
    return templates.TemplateResponse(
        request,
        "archive.html",
        {
            "grouped": dict(grouped),
            "items": items,
            "item_urls": {item.id: scope.url(f"/items/{item.slug}") for item in items},
            "facets": facet_groups(
                all_items,
                scope,
                stack_packages=browser.matched_packages,
            ),
            "stack_filter": (
                stack_filter(all_items, scope, browser.matched_packages)
                if browser.direct_dependencies
                else None
            ),
            "active_filters": selected_filters(scope),
            "scope": scope,
            "archive_url": scope.url("/archive"),
            "start_url": scope.url(f"/items/{start_item.slug}") if start_item else None,
            "reviewed_all": bool(items) and start_item is None,
            "screen": "archive",
        },
    )


def personal_summary(db: Session, session_id: str) -> dict:
    history = list(
        db.execute(
            select(Judgment, Item)
            .join(Item, Judgment.item_id == Item.id)
            .where(Judgment.session_id == session_id)
            .order_by(Judgment.created_at)
        )
    )

    def pattern_map(labels_for_item) -> list[dict[str, object]]:
        by_label: dict[str, list[Judgment]] = defaultdict(list)
        for judgment, item in history:
            for label in labels_for_item(item):
                by_label[label].append(judgment)

        rows = []
        for label, judgments in by_label.items():
            surfaced = sum(judgment.decision == "request_changes" for judgment in judgments)
            observations = len(judgments)
            if observations < 2:
                signal = "One observation — too early to call a pattern"
            elif surfaced / observations >= 0.67:
                signal = "Often surfaced"
            elif surfaced / observations <= 0.33:
                signal = "Usually left unstated"
            else:
                signal = "Mixed"
            rows.append(
                {
                    "label": label,
                    "surfaced": surfaced,
                    "observations": observations,
                    "signal": signal,
                }
            )
        return rows

    motif_map = pattern_map(lambda item: (item.motif,))
    topic_map = pattern_map(lambda item: item.topics)

    clean_history = [judgment for judgment, item in history if item.classification == "clean"]
    precision = None
    if len(clean_history) >= 2:
        personal_rate = 100 * sum(j.decision == "request_changes" for j in clean_history) / len(clean_history)
        rates = list(
            db.scalars(
                select(
                    func.avg(case((Judgment.decision == "request_changes", 1.0), else_=0.0))
                )
                .join(Item, Judgment.item_id == Item.id)
                .where(Item.classification == "clean")
                .group_by(Judgment.session_id)
            )
        )
        precision = {
            "personal": round(personal_rate),
            "median": round(100 * median(float(rate) for rate in rates)),
            "clean_count": len(clean_history),
        }

    return {
        "history_count": len(history),
        "clean_count": len(clean_history),
        "motif_map": motif_map,
        "topic_map": topic_map,
        "precision": precision,
    }


@app.get("/personal", response_class=HTMLResponse)
def personal_screen(request: Request, db: Database, session_id: Identity):
    return templates.TemplateResponse(
        request,
        "personal.html",
        {"summary": personal_summary(db, session_id), "screen": "personal"},
    )


@app.get("/settings", response_class=HTMLResponse)
def settings_screen(request: Request, db: Database, session_id: Identity):
    browser = db.get(BrowserSession, session_id)
    item_count = sum(
        bool(set(item.package_names).intersection(browser.matched_packages))
        for item in db.scalars(select(Item).order_by(Item.sort_order))
    )
    return templates.TemplateResponse(
        request,
        "settings.html",
        {
            "stack": {
                "configured": bool(browser.direct_dependencies),
                "dependencies": browser.direct_dependencies,
                "dependency_count": len(browser.direct_dependencies),
                "matched_packages": browser.matched_packages,
                "matched_package_count": len(browser.matched_packages),
                "item_count": item_count,
                "run_url": "/archive?stack=1",
            },
            "screen": "settings",
        },
    )


class CitedLine(BaseModel):
    path: str = Field(max_length=240)
    side: Literal["old", "new"]
    line: int = Field(ge=1)


class JudgmentPayload(BaseModel):
    decision: Literal["merge", "request_changes", "need_context"]
    time_to_judgment_ms: int = Field(ge=0, le=3_600_000)
    opened_contexts: list[str] = Field(default_factory=list, max_length=6)
    selected_lines: list[CitedLine] = Field(default_factory=list, max_length=40)


class ReflectionPayload(BaseModel):
    reason: str | None = Field(default=None, max_length=600)
    confidence: int | None = Field(default=None, ge=1, le=3)


class ManifestPayload(BaseModel):
    manifest: str = Field(min_length=1, max_length=100_000)


@app.get("/api/items/{slug}/context/{context_key}")
def item_context(slug: str, context_key: str, db: Database, _: Identity):
    item = find_item(db, slug)
    card = next((card for card in item.context_cards if card["key"] == context_key), None)
    if card is None:
        raise HTTPException(status_code=404, detail="Context card not found")
    return card


def citations_within(item: Item, cited: list[CitedLine]) -> list[dict[str, object]]:
    if not cited:
        return []
    allowed = cited_line_keys(build_files(item.files))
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
    session_id: Identity,
):
    item = find_item(db, slug)
    _, scope, _ = items_and_scope(db, request)
    reveal_url = scope.url(f"/items/{slug}/reveal")
    why_url = scope.url(f"/items/{slug}/why")
    existing = find_judgment(db, session_id, item.id)
    if existing is not None:
        return JSONResponse(
            {"detail": "Judgment is already locked", "reveal_url": reveal_url},
            status_code=409,
        )

    allowed_contexts = {card["key"] for card in item.context_cards}
    opened_contexts = list(dict.fromkeys(payload.opened_contexts))
    if not set(opened_contexts) <= allowed_contexts:
        raise HTTPException(status_code=422, detail="Unknown context card")

    judgment = Judgment(
        id=str(uuid4()),
        session_id=session_id,
        item_id=item.id,
        decision=payload.decision,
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
        return JSONResponse(
            {"detail": "Judgment is already locked", "reveal_url": reveal_url},
            status_code=409,
        )
    remember_resume(db, session_id, why_url)
    return {"judgment_id": judgment.id, "next_url": why_url}


@app.post("/api/judgments/{judgment_id}/reflection")
def save_reflection(
    request: Request,
    judgment_id: str,
    payload: ReflectionPayload,
    db: Database,
    session_id: Identity,
):
    _, scope, _ = items_and_scope(db, request)
    judgment = db.scalar(
        select(Judgment).where(
            Judgment.id == judgment_id,
            Judgment.session_id == session_id,
        )
    )
    if judgment is None:
        raise HTTPException(status_code=404, detail="Judgment not found")
    judgment.reason = payload.reason.strip() if payload.reason and payload.reason.strip() else None
    judgment.confidence = payload.confidence
    browser = db.get(BrowserSession, session_id)
    reveal_url = scope.url(f"/items/{judgment.item.slug}/reveal")
    browser.resume_path = reveal_url
    db.commit()
    return {"reveal_url": reveal_url}


@app.get("/api/items/{slug}/stats")
def item_stats(slug: str, db: Database, _: Identity):
    item = find_item(db, slug)
    return {"item": item.slug, **aggregate_for_item(db, item.id)}


def normalize_python_package(value: str) -> str:
    return re.sub(r"[-_.]+", "-", value).lower()


def parse_manifest(manifest: str) -> list[str]:
    lines = manifest.splitlines()
    looks_like_go = any(line.strip().startswith(("module ", "go ", "require ")) for line in lines)
    packages: set[str] = set()

    if looks_like_go:
        in_require_block = False
        for raw_line in lines:
            line = raw_line.split("//", 1)[0].strip()
            if line == "require (":
                in_require_block = True
                continue
            if in_require_block and line == ")":
                in_require_block = False
                continue
            if line.startswith("require "):
                line = line.removeprefix("require ").strip()
            elif not in_require_block:
                continue
            if line:
                packages.add(line.split()[0])
    else:
        for raw_line in lines:
            line = raw_line.split("#", 1)[0].strip()
            if not line or line.startswith(("-", "http://", "https://", "git+")):
                continue
            package = re.split(r"\s*(?:===|==|~=|!=|<=|>=|<|>|@|;|\[)", line, maxsplit=1)[0]
            if package:
                packages.add(normalize_python_package(package))
    return sorted(packages)


def match_dependencies(
    items: list[Item],
    dependencies: list[str],
) -> tuple[list[str], list[Item]]:
    dependency_set = set(dependencies)
    matched_packages: set[str] = set()
    matching_items: list[Item] = []
    for item in items:
        item_matched = False
        for fixture_package in item.package_names:
            normalized_fixture = (
                fixture_package
                if "/" in fixture_package
                else normalize_python_package(fixture_package)
            )
            if normalized_fixture in dependency_set:
                matched_packages.add(fixture_package)
                item_matched = True
        if item_matched:
            matching_items.append(item)
    return sorted(matched_packages), matching_items


@app.post("/api/manifest")
def save_manifest(
    payload: ManifestPayload,
    db: Database,
    session_id: Identity,
):
    dependencies = parse_manifest(payload.manifest)
    if not dependencies:
        raise HTTPException(
            status_code=422,
            detail="No direct dependencies were found. Paste a go.mod or requirements.txt.",
        )

    items = list(db.scalars(select(Item).order_by(Item.sort_order)))
    matched_packages, matching_items = match_dependencies(items, dependencies)

    browser = db.get(BrowserSession, session_id)
    browser.direct_dependencies = dependencies
    browser.matched_packages = matched_packages
    browser.manifest_prompt_dismissed = True
    db.commit()

    return {
        "dependency_count": len(dependencies),
        "matched_package_count": len(matched_packages),
        "matched_packages": matched_packages,
        "item_count": len(matching_items),
        "run_url": "/archive?stack=1",
    }


@app.post("/api/manifest/dismiss")
def dismiss_manifest_prompt(db: Database, session_id: Identity):
    browser = db.get(BrowserSession, session_id)
    browser.manifest_prompt_dismissed = True
    db.commit()
    return {"dismissed": True}


@app.delete("/api/manifest")
def clear_manifest(db: Database, session_id: Identity):
    browser = db.get(BrowserSession, session_id)
    browser.direct_dependencies = []
    browser.matched_packages = []
    browser.manifest_prompt_dismissed = True
    db.commit()
    return {"cleared": True}
