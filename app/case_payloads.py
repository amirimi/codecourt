"""Response shapes for cases and tracks. Before an attempt exists, nothing here names which answer is correct."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.account_topics import owner_topics, topic_labels
from app.case_reports import attempt_report, report_payload
from app.case_progress import Progress, Unsaved, latest_attempt, progress
from app.db import CaseAttempt, CaseReport
from app.patches import patch_summary
from app.practice import Case, Citation, Record, Track, track_of, tracks


StepState = Literal["done", "next", "open"]


def case_url(case: Case) -> str:
    return f"/cases/{case.key}"


def step_state(case: Case, summary: Progress) -> StepState:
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
            "position": track.position(summary.next_case.key),
            "title": summary.next_case.title,
            "url": case_url(summary.next_case),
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
                "position": track.position(case.key),
                "title": case.title,
                "topic": case.topic,
                "url": case_url(case),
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
        "service": [{"name": part.name, "signature": part.signature} for part in track.service],
        "next_step": {"label": track.next_step.label, "url": track.next_step.url, "note": track.next_step.note},
    }


def summary_payload(track: Track, summary: Progress) -> dict[str, object]:
    return {**track_payload(track), "progress": progress_payload(track, summary)}


def every_track(db: Session, owner_id: str, zone: ZoneInfo, now: datetime) -> list[tuple[Track, Progress]]:
    return [(track, progress(db, owner_id, track, zone, now, None)) for track in tracks()]


def shared_topics(track: Track, topics: frozenset[str]) -> int:
    return len(topics.intersection(track.topics))


def by_shared_topics(standing: list[tuple[Track, Progress]], topics: frozenset[str]) -> list[tuple[Track, Progress]]:
    """Tracks sharing more of the learner's topics first, keeping Practice's order between equals."""
    return sorted(standing, key=lambda entry: -shared_topics(entry[0], topics))


def featured(
    db: Session, owner_id: str, standing: list[tuple[Track, Progress]], topics: frozenset[str]
) -> tuple[Track, Progress]:
    """The track of the latest attempt, else the unfinished one sharing most of the learner's topics, else the first."""
    latest = db.scalar(
        select(CaseAttempt.case_key)
        .where(CaseAttempt.owner_id == owner_id)
        .order_by(CaseAttempt.created_at.desc())
        .limit(1)
    )
    for track, summary in standing:
        if latest is not None and track.case(latest) is not None:
            return track, summary
    for track, summary in by_shared_topics(standing, topics):
        if not summary.finished:
            return track, summary
    return standing[0]


def home_tracks(db: Session, owner_id: str, zone: ZoneInfo, now: datetime) -> dict[str, object]:
    """Home shows one track in full and names the others, so the band keeps one primary action. The learner's topics
    decide which track leads when no attempt does, and they head the page."""
    topics = owner_topics(db, owner_id)
    standing = every_track(db, owner_id, zone, now)
    track, summary = featured(db, owner_id, standing, topics)
    others = [
        {"key": other.key, "title": other.title, "url": f"/tracks/{other.key}", "completed": len(state.completed), "total": state.total}
        for other, state in by_shared_topics(standing, topics)
        if other.key != track.key
    ]
    return {"track": summary_payload(track, summary), "other_tracks": others, "topics": topic_labels(topics)}


def all_track_summaries(db: Session, owner_id: str, zone: ZoneInfo, now: datetime) -> list[dict[str, object]]:
    return [summary_payload(track, summary) for track, summary in every_track(db, owner_id, zone, now)]


def citation_payload(cite: Citation) -> dict[str, object]:
    return {"path": cite.path, "side": cite.side, "line": cite.line}


def attempt_payload(case: Case, attempt: CaseAttempt | Unsaved, report: CaseReport | None) -> dict[str, object]:
    """The result of one attempt, the first place the answer key, explanation, lesson, record and provenance appear."""
    answer = case.answer(attempt.answer_key)
    assert answer is not None, "A stored attempt names one of its case's answers."
    attempt_id = None
    number = None
    seen = False
    if isinstance(attempt, CaseAttempt):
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
        "lesson": case.lesson,
        "record": record_payload(case.record),
        "report": report_payload(report),
    }


def record_payload(record: Record | None) -> dict[str, object] | None:
    """What became of the real change, served only inside an attempt. Hashes and review notes stay with the author."""
    if record is None:
        return None
    return {
        "outcome": record.outcome,
        "outcome_label": record.outcome_label,
        "summary": record.summary,
        "evidence": [{"label": link.label, "url": link.url} for link in record.evidence],
        "checked_through": record.checked_through,
    }


def case_introduction(case: Case) -> dict[str, object]:
    """The same introduction every practice listing uses, so a case reads like the rest of Practice."""
    summary = patch_summary(case.files)
    return {
        "question": None,
        "heading": case.title,
        "situation": case.situation,
        "area": case.area,
        "background": None,
        "language": case.language,
        "file_count": summary["file_count"],
        "changed_lines": int(summary["additions"]) + int(summary["deletions"]),
        "project": case.repository,
        "version_context": None,
        "original_title": case.title,
    }


def case_payload(track: Track, case: Case) -> dict[str, object]:
    return {
        "introduction": case_introduction(case),
        "key": case.key,
        "position": track.position(case.key),
        "title": case.title,
        "topic": case.topic,
        "situation": case.situation,
        "question": case.question,
        "hint": case.hint,
        "repository": case.repository,
        "language": case.language,
        "answers": [{"key": answer.key, "label": answer.label} for answer in case.answers],
        "views": [
            {"key": view.key, "label": view.label, "path": view.path, "language": view.language, "source": view.source}
            for view in case.views
        ],
        **patch_summary(case.files),
    }


def case_screen_payload(db: Session, owner_id: str, case: Case, zone: ZoneInfo, now: datetime) -> dict[str, object]:
    track = track_of(case)
    latest = latest_attempt(db, owner_id, case.key)
    latest_payload = None
    if latest is not None:
        latest_payload = attempt_payload(case, latest, attempt_report(db, latest))
    return {
        "track": track_payload(track),
        "case": case_payload(track, case),
        "latest": latest_payload,
        "progress": progress_payload(track, progress(db, owner_id, track, zone, now, case.key)),
    }
