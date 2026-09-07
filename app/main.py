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
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import BrowserSession, Item, Judgment, SessionLocal, create_schema_with_retry, get_db
from app.filtering import ReviewScope, facet_groups, matching_items, selected_filters, stack_filter
from app.patches import cited_line_keys, patch_summary
from app.seed import seed_items


BASE_DIR = Path(__file__).parent
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"
COOKIE_NAME = "licode_session"
HOME_PATH = "/"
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


app = FastAPI(title="LiCode", docs_url=None, redoc_url=None, lifespan=lifespan)
app.mount(
    "/assets",
    StaticFiles(directory=FRONTEND_DIST / "assets", check_dir=False),
    name="frontend-assets",
)


def valid_session_id(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(UUID(value))
    except ValueError:
        return None


@app.middleware("http")
async def anonymous_identity(request: Request, call_next):
    if request.url.path.startswith("/assets/"):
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
        resume_path=HOME_PATH,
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
    if browser is None:
        raise RuntimeError("Anonymous browser session was not initialized.")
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


def judged_item_ids(db: Session, session_id: str) -> set[int]:
    return set(
        db.scalars(select(Judgment.item_id).where(Judgment.session_id == session_id))
    )


def response_counts(db: Session) -> dict[int, int]:
    rows = db.execute(
        select(Judgment.item_id, func.count(Judgment.id)).group_by(Judgment.item_id)
    ).all()
    return {item_id: count for item_id, count in rows}


def next_unjudged_item(
    db: Session,
    session_id: str,
    current: Item,
    candidates: list[Item],
) -> Item | None:
    judged = judged_item_ids(db, session_id)
    remaining = [item for item in candidates if item.id not in judged]
    return next((item for item in remaining if item.sort_order > current.sort_order), None) or (
        remaining[0] if remaining else None
    )


def scope_payload(scope: ReviewScope, scoped_items: list[Item]) -> dict[str, object]:
    return {
        "query": scope.query_string,
        "active": scope.active,
        "item_count": len(scoped_items),
        "archive_url": scope.url("/archive"),
    }


def review_item_payload(item: Item) -> dict[str, object]:
    return {
        "slug": item.slug,
        "repository": item.repository,
        "version_context": item.version_context,
        "title": item.title,
        "purpose": item.purpose,
        "language": item.language,
        "tier": item.tier,
        "context_cards": [
            {
                "key": card["key"],
                "label": card["label"],
            }
            for card in item.context_cards
        ],
        **patch_summary(item.files),
    }


def review_card_payload(item: Item, reviewed: bool, response_count: int) -> dict[str, object]:
    summary = patch_summary(item.files)
    return {
        "slug": item.slug,
        "repository": item.repository,
        "version_context": item.version_context,
        "title": item.title,
        "purpose": item.purpose,
        "language": item.language,
        "topics": item.topics,
        "tier": item.tier,
        "file_count": summary["file_count"],
        "additions": summary["additions"],
        "deletions": summary["deletions"],
        "response_count": response_count,
        "reviewed": reviewed,
        "url": f"/items/{item.slug}/reveal" if reviewed else f"/items/{item.slug}",
    }


def judgment_payload(judgment: Judgment) -> dict[str, object]:
    return {
        "id": judgment.id,
        "decision": judgment.decision,
        "decision_label": DECISION_LABELS[judgment.decision],
        "reason": judgment.reason,
        "confidence": judgment.confidence,
        "time_to_judgment_ms": judgment.time_to_judgment_ms,
        "opened_contexts": judgment.opened_contexts,
        "selected_lines": judgment.selected_lines,
    }


def aggregate_for_item(db: Session, item_id: int) -> dict[str, object]:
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
def index(db: Database, session_id: Identity):
    browser = db.get(BrowserSession, session_id)
    if browser.resume_path and browser.resume_path != HOME_PATH:
        return RedirectResponse(browser.resume_path, status_code=307)
    return frontend_document()


@app.get("/api/home")
def home_payload(db: Database, session_id: Identity):
    featured = db.scalar(select(Item).where(Item.featured.is_(True)))
    if featured is None:
        raise HTTPException(status_code=404, detail="No featured item is configured")
    items = list(db.scalars(select(Item).order_by(Item.sort_order)))
    judged = judged_item_ids(db, session_id)
    counts = response_counts(db)
    browser = db.get(BrowserSession, session_id)
    scope = ReviewScope()
    unjudged = [item for item in items if item.id not in judged]
    return {
        "featured": review_card_payload(
            featured,
            featured.id in judged,
            counts.get(featured.id, 0),
        ),
        "corpus": [
            review_card_payload(item, item.id in judged, counts.get(item.id, 0))
            for item in items
        ],
        "facets": facet_groups(items, scope, stack_packages=browser.matched_packages),
        "stack_filter": (
            stack_filter(items, scope, browser.matched_packages)
            if browser.direct_dependencies
            else None
        ),
        "item_count": len(items),
        "reviewed_count": len(items) - len(unjudged),
        "response_count": sum(counts.values()),
        "start_url": f"/items/{unjudged[0].slug}" if unjudged else None,
    }


@app.get("/api/items/{slug}")
def item_screen_payload(
    request: Request,
    slug: str,
    db: Database,
    session_id: Identity,
):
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
    return {
        "item": review_item_payload(item),
        "judgment": judgment_payload(judgment) if judgment else None,
        "show_shortcut_hint": show_shortcut_hint,
        "reveal_url": scope.url(f"/items/{slug}/reveal"),
        "scope": scope_payload(scope, scoped_items),
    }


@app.get("/api/items/{slug}/reflection")
def reflection_screen_payload(
    request: Request,
    slug: str,
    db: Database,
    session_id: Identity,
):
    item = find_item(db, slug)
    _, scope, scoped_items = items_and_scope(db, request)
    judgment = find_judgment(db, session_id, item.id)
    if judgment is None:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Make a judgment before reflecting.",
                "item_url": scope.url(f"/items/{slug}"),
            },
        )
    remember_resume(db, session_id, scope.url(f"/items/{slug}/why"))
    return {
        "item": {"slug": item.slug, "repository": item.repository, "title": item.title},
        "judgment": judgment_payload(judgment),
        "scope": scope_payload(scope, scoped_items),
    }


@app.get("/api/items/{slug}/reveal")
def reveal_screen_payload(
    request: Request,
    slug: str,
    db: Database,
    session_id: Identity,
):
    item = find_item(db, slug)
    _, scope, scoped_items = items_and_scope(db, request)
    judgment = find_judgment(db, session_id, item.id)
    if judgment is None:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Make a judgment before viewing the outcome.",
                "item_url": scope.url(f"/items/{slug}"),
            },
        )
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
    next_url = scope.url(f"/items/{next_item.slug}") if next_item else scope.url("/archive")
    return {
        "item": {
            "slug": item.slug,
            "repository": item.repository,
            "title": item.title,
            "classification": item.classification,
            "outcome": item.outcome,
            "motif": item.motif,
            "difficulty_tier": item.difficulty_tier,
            "explanation": item.explanation,
            "commit_url": item.commit_url,
            "provenance_label": item.provenance_label,
            "outcome_url": item.outcome_url,
            "outcome_link_label": item.outcome_link_label,
            "comparison_note": item.comparison_note,
            "argument_for": item.argument_for,
            "argument_against": item.argument_against,
            "language": item.language,
            **patch_summary(item.files),
        },
        "judgment": judgment_payload(judgment),
        "stats": aggregate_for_item(db, item.id),
        "next_item": (
            {"slug": next_item.slug, "repository": next_item.repository, "title": next_item.title}
            if next_item
            else None
        ),
        "next_url": next_url,
        "show_manifest_prompt": show_manifest_prompt,
        "completed_items": completed_items,
        "scope": scope_payload(scope, scoped_items),
    }


@app.get("/api/archive")
def archive_screen_payload(request: Request, db: Database, session_id: Identity):
    all_items, scope, items = items_and_scope(db, request)
    browser = db.get(BrowserSession, session_id)
    judged = judged_item_ids(db, session_id)
    counts = response_counts(db)
    start_item = next((item for item in items if item.id not in judged), None)
    return {
        "items": [
            {
                **review_card_payload(item, item.id in judged, counts.get(item.id, 0)),
                "motif": item.motif,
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
    }


def personal_summary(db: Session, session_id: str) -> dict[str, object]:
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
                signal = "ONE OBSERVATION — TOO EARLY TO CALL A PATTERN."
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
        personal_rate = 100 * sum(
            judgment.decision == "request_changes" for judgment in clean_history
        ) / len(clean_history)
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


@app.get("/api/personal")
def personal_screen_payload(db: Database, session_id: Identity):
    return personal_summary(db, session_id)


def stack_payload(db: Session, browser: BrowserSession) -> dict[str, object]:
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
def settings_screen_payload(db: Database, session_id: Identity):
    browser = db.get(BrowserSession, session_id)
    return {"stack": stack_payload(db, browser)}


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
    return {"judgment_id": judgment.id, "next_url": why_url, "reveal_url": reveal_url}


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
    items: list[Item], dependencies: list[str]
) -> tuple[list[str], list[Item]]:
    dependency_set = set(dependencies)
    matched_packages: set[str] = set()
    matching_items: list[Item] = []
    for item in items:
        item_matched = False
        for fixture_package in item.package_names:
            normalized_fixture = (
                fixture_package if "/" in fixture_package else normalize_python_package(fixture_package)
            )
            if normalized_fixture in dependency_set:
                matched_packages.add(fixture_package)
                item_matched = True
        if item_matched:
            matching_items.append(item)
    return sorted(matched_packages), matching_items


@app.post("/api/manifest")
def save_manifest(payload: ManifestPayload, db: Database, session_id: Identity):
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


def frontend_document() -> FileResponse:
    index_file = FRONTEND_DIST / "index.html"
    if not index_file.is_file():
        raise HTTPException(
            status_code=503,
            detail="Frontend build is missing. Run `npm run build` in frontend/.",
        )
    return FileResponse(index_file)


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str, _: Identity):
    if path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not found")

    requested = (FRONTEND_DIST / path).resolve()
    if requested.is_relative_to(FRONTEND_DIST.resolve()) and requested.is_file():
        return FileResponse(requested)

    return frontend_document()
