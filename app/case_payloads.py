"""Response shapes for cases and journeys. Before a call is kept, nothing here carries an echo, Unwind or the lesson."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, assert_never
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.account_topics import owner_profile, owner_tags, tag_labels
from app.case_reports import report_on, report_payload
from app.case_progress import Progress, kept_call, progress
from app.db import CaseAttempt, CaseReport
from app.language_pages import LanguageKey, grouped, journeys_in, language_pages, page_for
from app.patches import excerpt, patch_summary
from app.practice import Case, Citation, DiffCitation, Event, Illustration, Scene, Journey, Service, ViewCitation, find_case, journey_of, journeys
from app.search_copy import case_title, journey_title, site_page_title
from app.site_pages import section_payload, site_page_payload
from app.suggestions import Profile, by_shared_topics, closest


StepState = Literal["done", "next"]


def case_url(case: Case) -> str:
    return f"/cases/{case.key}"


def reached(journey: Journey, summary: Progress) -> list[tuple[Case, StepState]]:
    """Every challenge this learner completed and the first one they have not, in journey order. No payload lists any
    other, so a journey discloses only its count of the challenges ahead."""
    steps: list[tuple[Case, StepState]] = []
    waiting = False
    for case in journey.cases:
        if case.key in summary.completed:
            steps.append((case, "done"))
        elif not waiting:
            steps.append((case, "next"))
            waiting = True
    return steps


def progress_payload(journey: Journey, summary: Progress) -> dict[str, object]:
    next_case = None
    if summary.next_case is not None:
        next_case = {
            "key": summary.next_case.key,
            "position": journey.position(summary.next_case.key),
            "title": summary.next_case.title,
            "url": case_url(summary.next_case),
        }
    return {
        "total": summary.total,
        "completed": len(summary.completed),
        "finished": summary.finished,
        "streak": summary.streak,
        "next": next_case,
        "steps": [
            {
                "key": case.key,
                "position": journey.position(case.key),
                "title": case.title,
                "topic": case.topic,
                "url": case_url(case),
                "state": state,
            }
            for case, state in reached(journey, summary)
        ],
    }


def language_link(language: str) -> dict[str, str] | None:
    page = page_for(language)
    if page is None:
        return None
    return {"label": page.link, "url": page.path}


def service_payload(service: Service | None) -> dict[str, object] | None:
    if service is None:
        return None
    return {
        "repository": service.repository,
        "parts": [{"name": part.name, "signature": part.signature} for part in service.parts],
    }


def journey_payload(journey: Journey) -> dict[str, object]:
    return {
        "key": journey.key,
        "title": journey.title,
        "page_title": journey_title(journey),
        "language": journey.language,
        "language_page": language_link(journey.language),
        "destination": journey.destination,
        "introduction": journey.introduction,
        "url": f"/journeys/{journey.key}",
        "service": service_payload(journey.service),
    }


def entry_url(journey: Journey, summary: Progress) -> str:
    """Entering a journey opens the first challenge the learner has not finished, or the journey once all are."""
    if summary.next_case is None:
        return f"/journeys/{journey.key}"
    return case_url(summary.next_case)


def summary_payload(journey: Journey, summary: Progress) -> dict[str, object]:
    return {**journey_payload(journey), "progress": progress_payload(journey, summary)}


def every_journey(db: Session, owner_id: str, zone: ZoneInfo, now: datetime) -> list[tuple[Journey, Progress]]:
    return [(journey, progress(db, owner_id, journey, zone, now, None)) for journey in journeys()]


def following(
    db: Session, owner_id: str, journey: Journey, summary: Progress, zone: ZoneInfo, now: datetime
) -> dict[str, object] | None:
    """The unfinished journey to offer after a finished one, entered at its first open case. None until this journey is
    finished, and again once every journey is."""
    if not summary.finished:
        return None
    states = {other.key: state for other, state in every_journey(db, owner_id, zone, now)}
    waiting = [other for other in journeys() if not states[other.key].finished]
    chosen = closest(journey, waiting, journeys(), owner_profile(db, owner_id))
    if chosen is None:
        return None
    return {"title": chosen.title, "destination": chosen.destination, "url": entry_url(chosen, states[chosen.key])}


def journey_standing(
    db: Session, owner_id: str, journey: Journey, zone: ZoneInfo, now: datetime, current: str | None
) -> dict[str, object]:
    """Where the learner stands in a journey and, once it is finished, the journey to take next."""
    summary = progress(db, owner_id, journey, zone, now, current)
    return {
        "progress": progress_payload(journey, summary),
        "following": following(db, owner_id, journey, summary, zone, now),
    }


def featured(
    db: Session, owner_id: str, standing: list[tuple[Journey, Progress]], profile: Profile
) -> tuple[Journey, Progress]:
    """The unfinished journey of the latest attempt, else the unfinished one sharing most of the learner's profile, else the
    first. A journey of one finishes with its only call, so the next one leads Home after it."""
    latest = db.scalar(
        select(CaseAttempt.case_key)
        .where(CaseAttempt.owner_id == owner_id)
        .order_by(CaseAttempt.created_at.desc())
        .limit(1)
    )
    for journey, summary in standing:
        if latest is not None and journey.case(latest) is not None and not summary.finished:
            return journey, summary
    for journey, summary in by_shared_topics(standing, profile):
        if not summary.finished:
            return journey, summary
    return standing[0]


def home_journeys(db: Session, owner_id: str, profile: Profile, zone: ZoneInfo, now: datetime) -> dict[str, object]:
    """Home shows one journey in full and names the others, so the band keeps one primary action. The learner's profile
    decides which journey leads when no attempt does, and their saved topics head the page."""
    standing = every_journey(db, owner_id, zone, now)
    journey, summary = featured(db, owner_id, standing, profile)
    others = [
        {"key": other.key, "title": other.title, "url": entry_url(other, state), "completed": len(state.completed), "total": state.total}
        for other, state in by_shared_topics(standing, profile)
        if other.key != journey.key
    ]
    return {
        "journey": summary_payload(journey, summary),
        "other_journeys": others,
        "in_progress": [other for other in others if 0 < other["completed"] < other["total"]],
        "topics": tag_labels(owner_tags(db, owner_id)),
        "specimen": specimen_payload(summary.next_case or journey.cases[0]),
    }


def specimen_payload(case: Case) -> dict[str, object]:
    """The lines around a change's first edit, as Home shows them before a call."""
    return {"key": case.key, "url": case_url(case), "introduction": case_introduction(case), **excerpt(case.files)}


def case_links(journey: Journey) -> list[dict[str, str]]:
    """Every case a journey holds, by title and address. A title says nothing about an outcome, and each address is public."""
    return [{"key": case.key, "title": case.title, "url": case_url(case)} for case in journey.cases]


def all_journey_summaries(db: Session, owner_id: str, zone: ZoneInfo, now: datetime) -> list[dict[str, object]]:
    """The catalog: each journey as Home shows it, with a link to every case it holds."""
    return [
        {**summary_payload(journey, summary), "cases": case_links(journey)}
        for journey, summary in every_journey(db, owner_id, zone, now)
    ]


def citation_payload(cite: Citation) -> dict[str, object]:
    match cite:
        case DiffCitation():
            return {"kind": "diff", "path": cite.path, "side": cite.side, "line": cite.line}
        case ViewCitation():
            return {"kind": "view", "view": cite.view, "line": cite.line}
        case _:
            assert_never(cite)


def scene_payload(scene: Scene) -> dict[str, object]:
    return {
        "key": scene.key,
        "label": scene.label,
        "hide": list(scene.hide),
        "steps": [
            {
                "title": step.title,
                "text": step.text,
                "cite": citation_payload(step.cite),
                "lit": list(step.lit),
                "warn": list(step.warn),
            }
            for step in scene.steps
        ],
    }


def event_scene_payload(event: Event, illustration: Illustration | None) -> dict[str, object] | None:
    if event.scene is None:
        return None
    assert illustration is not None, "An event shows a scene only in an illustrated case."
    scene = illustration.scene(event.scene)
    assert scene is not None, "An event's scene is one its illustration draws."
    return scene_payload(scene)


def event_payload(event: Event, illustration: Illustration | None) -> dict[str, object]:
    return {
        "date": event.date,
        "kind": event.kind,
        "tab": event.tab,
        "title": event.title,
        "text": event.text,
        "aside": event.aside,
        "cites": [citation_payload(cite) for cite in event.cites],
        "sources": [
            {"label": source.label, "url": source.url, "quote": source.quote, "kind": source.kind} for source in event.sources
        ],
        "scene": event_scene_payload(event, illustration),
    }


def illustration_payload(illustration: Illustration | None) -> dict[str, object] | None:
    """The drawing as the page may show it before a call: no after-call part, and only the before-call scenes."""
    if illustration is None:
        return None
    return {
        "label": illustration.label,
        "svg": illustration.drawing.before_call,
        "scenes": [scene_payload(scene) for scene in illustration.before_call],
    }


def full_drawing(illustration: Illustration | None) -> str | None:
    if illustration is None:
        return None
    return illustration.drawing.full


def unwind_payload(case: Case) -> dict[str, object]:
    """What became of the change, or what its code does when the case reconstructs no history. Served only after a
    call. Hashes and review notes stay with the author."""
    heading = "What this code does"
    outcome = "authored"
    checked_through = None
    if case.record is not None:
        heading = case.record.outcome_label
        outcome = case.record.outcome
        checked_through = case.record.checked_through
    return {
        "heading": heading,
        "outcome": outcome,
        "checked_through": checked_through,
        "illustration": full_drawing(case.illustration),
        "events": [event_payload(event, case.illustration) for event in case.unwind],
    }


def attempt_payload(case: Case, attempt: CaseAttempt, report: CaseReport | None) -> dict[str, object]:
    """The kept call, the first place its echo, Unwind, lesson and provenance appear."""
    direction = case.direction(attempt.direction_key)
    assert direction is not None, "A stored call names one of its case's directions."
    return {
        "id": attempt.id,
        "seen": attempt.seen_at is not None,
        "direction": direction.key,
        "direction_label": direction.label,
        "note": attempt.note,
        "echo": direction.echo,
        "taken": {"key": case.taken.key, "label": case.taken.label, "heading": taken_heading(case)},
        "unwind": unwind_payload(case),
        "provenance": {
            "kind": case.provenance.kind,
            "label": case.provenance.label,
            "note": case.provenance.note,
            "link_label": case.provenance.link_label,
            "link_url": case.provenance.link_url,
        },
        "lesson": case.lesson,
        "report": report_payload(report),
    }


def taken_heading(case: Case) -> str:
    """What the second line of the comparison names: the project's direction, or the requirement's for a written case."""
    match case.provenance.kind:
        case "adapted":
            return "What the project did"
        case "authored":
            return "What the requirement asks"
        case _:
            assert_never(case.provenance.kind)


def case_introduction(case: Case) -> dict[str, object]:
    """How Home and a case page introduce a case, with nothing about its outcome."""
    summary = patch_summary(case.files)
    return {
        "question": None,
        "heading": case.title,
        "situation": case.situation,
        "area": case.area,
        "context": case.context,
        "language": case.language,
        "file_count": summary["file_count"],
        "changed_lines": int(summary["additions"]) + int(summary["deletions"]),
        "project": case.repository,
        "version_context": None,
        "original_title": case.title,
    }


def case_payload(journey: Journey, case: Case) -> dict[str, object]:
    return {
        "introduction": case_introduction(case),
        "key": case.key,
        "position": journey.position(case.key),
        "title": case.title,
        "page_title": case_title(case),
        "topic": case.topic,
        "situation": case.situation,
        "repository": case.repository,
        "language": case.language,
        "directions": [
            {"key": direction.key, "label": direction.label, "detail": direction.detail} for direction in case.directions
        ],
        "views": [
            {
                "key": view.key,
                "label": view.label,
                "path": view.path,
                "language": view.language,
                "source": view.source,
                "kind": view.kind,
            }
            for view in case.views
        ],
        "illustration": illustration_payload(case.illustration),
        **patch_summary(case.files),
    }


def case_screen_payload(db: Session, owner_id: str, case: Case, zone: ZoneInfo, now: datetime) -> dict[str, object]:
    journey = journey_of(case)
    kept = kept_call(db, owner_id, case.key)
    kept_payload = None
    if kept is not None:
        kept_payload = attempt_payload(case, kept, report_on(db, kept))
    return {
        "journey": journey_payload(journey),
        "case": case_payload(journey, case),
        "attempt": kept_payload,
        **journey_standing(db, owner_id, journey, zone, now, case.key),
    }


def call_entries(db: Session, owner_id: str) -> list[dict[str, object]]:
    """Every call this owner kept, for History, with the journey it belongs to and the direction it took."""
    entries = []
    for attempt in db.scalars(select(CaseAttempt).where(CaseAttempt.owner_id == owner_id)):
        case = find_case(attempt.case_key)
        assert case is not None, "A kept call names a case the fixtures hold."
        direction = case.direction(attempt.direction_key)
        assert direction is not None, "A kept call names one of its case's directions."
        entries.append(
            {
                "kind": "call",
                "id": attempt.id,
                "title": case.title,
                "journey": journey_of(case).title,
                "direction": direction.label,
                "url": case_url(case),
                "at": attempt.created_at.isoformat(),
            }
        )
    return entries


def journey_listing(journey: Journey) -> dict[str, object]:
    """A journey with every case it holds, as the public pages list it."""
    return {
        "key": journey.key,
        "title": journey.title,
        "destination": journey.destination,
        "url": f"/journeys/{journey.key}",
        "cases": case_links(journey),
    }


def catalog_listing() -> list[dict[str, object]]:
    return [journey_listing(journey) for journey in journeys()]


def language_groups(key: LanguageKey) -> list[dict[str, object]]:
    page = language_pages()[key]
    return [
        {
            "heading": group.heading,
            "text": group.text,
            "journeys": [journey_listing(journey) for journey in group.journeys],
        }
        for group in grouped(page, journeys_in(page))
    ]


def language_payload(key: LanguageKey) -> dict[str, object]:
    page = language_pages()[key]
    return {
        "page_title": site_page_title(key),
        "heading": page.heading,
        "sections": [section_payload(section) for section in page.sections],
        "groups": language_groups(key),
    }


def about_payload() -> dict[str, object]:
    """What CodeCourt is, in the words the server also writes, and the whole catalog."""
    return {"page": site_page_payload("about", site_page_title("about")), "journeys": catalog_listing()}
