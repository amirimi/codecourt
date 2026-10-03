"""Response shapes for tracks. Before an attempt exists, nothing here names which answer is correct."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.db import TrackAttempt
from app.patches import patch_summary
from app.track_progress import Progress, Unsaved, latest_attempt, progress
from app.tracks import Citation, Track, TrackCase, tracks


StepState = Literal["done", "next", "open"]


def case_url(track: Track, case: TrackCase) -> str:
    return f"/tracks/{track.key}/{case.key}"


def step_state(case: TrackCase, summary: Progress) -> StepState:
    if case.key in summary.completed:
        return "done"
    if summary.next_case is not None and summary.next_case.key == case.key:
        return "next"
    return "open"


def progress_payload(track: Track, summary: Progress) -> dict[str, object]:
    next_case = None
    if summary.next_case is not None:
        next_case = {
            "key": summary.next_case.key,
            "position": summary.next_case.position,
            "title": summary.next_case.title,
            "url": case_url(track, summary.next_case),
        }
    return {
        "total": summary.total,
        "completed": len(summary.completed),
        "finished": summary.finished,
        "first_try_correct": summary.first_try_correct,
        "streak": summary.streak,
        "next": next_case,
        "steps": [
            {
                "key": case.key,
                "position": case.position,
                "title": case.title,
                "concept": case.concept,
                "url": case_url(track, case),
                "state": step_state(case, summary),
            }
            for case in track.cases
        ],
    }


def track_payload(track: Track) -> dict[str, object]:
    return {
        "key": track.key,
        "title": track.title,
        "repository": track.repository,
        "language": track.language,
        "destination": track.destination,
        "introduction": track.introduction,
        "url": f"/tracks/{track.key}",
        "service": [{"name": part.name, "role": part.role} for part in track.service],
        "next_step": {"label": track.next_step.label, "url": track.next_step.url, "note": track.next_step.note},
    }


def track_summary(db: Session, owner_id: str, zone: ZoneInfo, now: datetime) -> dict[str, object]:
    """The first track and where this learner stands in it, for Home and Practice."""
    track = tracks()[0]
    return {**track_payload(track), "progress": progress_payload(track, progress(db, owner_id, track, zone, now, None))}


def citation_payload(cite: Citation) -> dict[str, object]:
    return {"path": cite.path, "side": cite.side, "line": cite.line}


def attempt_payload(case: TrackCase, attempt: TrackAttempt | Unsaved) -> dict[str, object]:
    """The result of one attempt, which is the first place the answer key, explanation and provenance appear."""
    answer = case.answer(attempt.answer_key)
    assert answer is not None, "A stored attempt names one of its case's answers."
    attempt_id = None
    number = None
    seen = False
    if isinstance(attempt, TrackAttempt):
        attempt_id = attempt.id
        number = attempt.number
        seen = attempt.seen_at is not None
    return {
        "id": attempt_id,
        "number": number,
        "seen": seen,
        "answer": answer.key,
        "answer_label": answer.label,
        "correct": answer.correct,
        "result": answer.result,
        "explanation": answer.explanation,
        "cites": [citation_payload(cite) for cite in answer.cites],
        "correct_answer": case.correct_answer.key,
        "provenance": {
            "kind": case.provenance.kind,
            "label": case.provenance.label,
            "note": case.provenance.note,
            "link_label": case.provenance.link_label,
            "link_url": case.provenance.link_url,
        },
    }


def case_introduction(track: Track, case: TrackCase) -> dict[str, object]:
    """The same introduction every practice listing uses, so a track case reads like the rest of Practice."""
    summary = patch_summary(case.files)
    return {
        "question": None,
        "heading": case.title,
        "situation": case.situation,
        "area": "Cancellation",
        "background": None,
        "language": track.language,
        "file_count": summary["file_count"],
        "changed_lines": int(summary["additions"]) + int(summary["deletions"]),
        "project": track.repository,
        "version_context": None,
        "original_title": case.title,
    }


def case_payload(track: Track, case: TrackCase) -> dict[str, object]:
    return {
        "introduction": case_introduction(track, case),
        "key": case.key,
        "position": case.position,
        "title": case.title,
        "concept": case.concept,
        "situation": case.situation,
        "question": case.question,
        "hint": case.hint,
        "repository": track.repository,
        "language": track.language,
        "answers": [{"key": answer.key, "label": answer.label} for answer in case.answers],
        "views": [
            {"key": view.key, "label": view.label, "path": view.path, "language": view.language, "source": view.source}
            for view in case.views
        ],
        **patch_summary(case.files),
    }


def case_screen_payload(db: Session, owner_id: str, track: Track, case: TrackCase, zone: ZoneInfo, now: datetime) -> dict[str, object]:
    latest = latest_attempt(db, owner_id, case.key)
    latest_payload = None
    if latest is not None:
        latest_payload = attempt_payload(case, latest)
    return {
        "track": track_payload(track),
        "case": case_payload(track, case),
        "latest": latest_payload,
        "progress": progress_payload(track, progress(db, owner_id, track, zone, now, case.key)),
    }
