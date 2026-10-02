"""One reading of everything an owner has done, across practice and investigation.

Practice judgments, carries, investigations and kept checks stay in their own tables. This module projects
them into entries that Home, History, Investigate and Patterns share, so each page describes the same work
with the same words. Practice results and investigation results are never merged into one score.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cases import authored_cases, find_case
from app.cases.model import AuthoredCase
from app.db import Carry, Investigation, Item, Judgment, Owner
from app.evidence import RunIdentity, interpret, stale_reasons
from app.identity import HOME_PATH
from app.investigation import InvestigationState, Prediction, current_identity, fold
from app.investigation_payloads import check_summary, workbench_url
from app.investigation_store import events_of
from app.review import CARRY_OUTCOME_LABELS, DECISION_LABELS
from app.runtime import pinned_environment


@dataclass(frozen=True)
class LoadedInvestigation:
    case: AuthoredCase
    investigation: Investigation
    state: InvestigationState
    current: RunIdentity
    event_count: int

    @property
    def started(self) -> bool:
        return self.event_count > 0


def load_investigation(db: Session, investigation: Investigation) -> LoadedInvestigation:
    case = find_case(investigation.case_key)
    assert case is not None, "Investigations name only authored cases."
    events = events_of(db, investigation)
    state = fold(case, events)
    return LoadedInvestigation(
        case=case,
        investigation=investigation,
        state=state,
        current=current_identity(case, state, pinned_environment()),
        event_count=len(events),
    )


def owner_investigations(db: Session, owner_id: str) -> list[LoadedInvestigation]:
    investigations = db.scalars(
        select(Investigation).where(Investigation.owner_id == owner_id).order_by(Investigation.created_at)
    )
    return [load_investigation(db, investigation) for investigation in investigations]


def call_phrase(loaded: LoadedInvestigation) -> str | None:
    covering = loaded.state.call_covering(loaded.current)
    if covering is not None:
        return f"Your call: {DECISION_LABELS[covering.decision]}"
    latest = loaded.state.latest_decision
    if latest is None:
        return None
    label = DECISION_LABELS[latest.decision]
    if latest.snapshot != loaded.current.snapshot:
        return f"Your {label} call covers earlier code and needs reaffirming"
    if latest.basis is None:
        return f"Your {label} call never recorded the harness and runtime it covered and needs reaffirming"
    if latest.basis.environment != loaded.current.environment:
        return f"Your {label} call was made in another runtime and needs reaffirming"
    return f"Your {label} call was made against another harness or comparison and needs reaffirming"


def latest_settled(loaded: LoadedInvestigation) -> str | None:
    for run in reversed(loaded.state.runs):
        if stale_reasons(run.identity, loaded.current, "run"):
            continue
        reading = interpret(loaded.case, run.check, run.outcome)
        if reading.status != "unresolved":
            return f"latest settling run {reading.status}"
    return None


def stage(loaded: LoadedInvestigation) -> str:
    """Where the work stands, in the order the workbench asks for it."""
    state = loaded.state
    if not loaded.started:
        return "not_started"
    if state.prediction is None:
        return "predicting"
    if not state.runs:
        return "choosing_evidence"
    covering = state.call_covering(loaded.current)
    if covering is None:
        return "deciding"
    for entry in state.kept:
        run = state.run(entry.run)
        if run is not None and not stale_reasons(run.identity, loaded.current, "run"):
            return "kept"
    return "keeping"


STAGE_LABELS = {
    "not_started": "Opened, nothing recorded",
    "predicting": "Waiting for a prediction",
    "choosing_evidence": "Prediction recorded, no checks run",
    "deciding": "Evidence gathered, no current call",
    "keeping": "Call made, evidence not kept",
    "kept": "Evidence kept",
}


def investigation_summary(loaded: LoadedInvestigation) -> dict[str, object]:
    state = loaded.state
    current_stage = stage(loaded)
    details = [
        part
        for part in (prediction_phrase(state), runs_phrase(state), latest_settled(loaded), edited_phrase(loaded))
        if part
    ]
    call = call_phrase(loaded)
    if call:
        details.append(call)
    if state.kept:
        details.append(f"{len(state.kept)} kept")
    return {
        "kind": "investigation",
        "id": loaded.investigation.id,
        "case_key": loaded.case.key,
        "title": loaded.case.title,
        "provenance": loaded.case.provenance_label,
        "outcome_type": "Scoped execution evidence",
        "stage": current_stage,
        "stage_label": STAGE_LABELS[current_stage],
        "unfinished": current_stage not in ("kept", "not_started"),
        "details": details,
        "url": workbench_url(loaded.case.key, loaded.investigation.id, None),
        "started_at": loaded.investigation.created_at.isoformat(),
        "last_activity": last_moment(loaded).isoformat(),
        "kept": [check_summary(kept, loaded.current) for kept in state.kept],
    }


def last_moment(loaded: LoadedInvestigation) -> datetime:
    return loaded.state.last_activity or loaded.investigation.created_at


def runs_phrase(state: InvestigationState) -> str | None:
    if not state.runs:
        return None
    if len(state.runs) == 1:
        return "1 run"
    return f"{len(state.runs)} runs"


def edited_phrase(loaded: LoadedInvestigation) -> str | None:
    if loaded.state.current_source(loaded.case) == loaded.case.proposed_source:
        return None
    return "code edited"


def prediction_phrase(state: InvestigationState) -> str | None:
    match state.prediction:
        case None:
            return None
        case Prediction():
            return "prediction recorded"
        case _:
            return "prediction skipped"


PRACTICE_STAGES = {
    "carry": "Outcome read, carry not answered",
    "judged": "Answer submitted, next step open",
    "case": "Opened, no call yet",
}


def practice_in_progress(db: Session, owner_id: str) -> dict[str, object] | None:
    """The practice item this browser left open, read from the resume path without redirecting anyone to it."""
    browser = db.get(Owner, owner_id)
    if browser is None or not browser.resume_path or browser.resume_path == HOME_PATH:
        return None
    path = browser.resume_path.split("?")[0].strip("/").split("/")
    if len(path) < 2 or path[0] != "items":
        return None
    item = db.scalar(select(Item).where(Item.slug == path[1]))
    if item is None:
        return None
    url = browser.resume_path
    step = "case"
    if len(path) > 2 and path[2] == "carry":
        step = "carry"
    elif len(path) > 2:
        url = url.replace(f"/items/{item.slug}/{path[2]}", f"/items/{item.slug}", 1)
    if step == "case" and judged(db, owner_id, item):
        step = "judged"
    return {
        "kind": "practice",
        "slug": item.slug,
        "title": item.title,
        "repository": item.repository,
        "provenance": f"Historical change · {item.repository}",
        "outcome_type": "Recorded outcome",
        "stage_label": PRACTICE_STAGES[step],
        "url": url,
    }


def judged(db: Session, owner_id: str, item: Item) -> bool:
    return db.scalar(select(Judgment.id).where(Judgment.owner_id == owner_id, Judgment.item_id == item.id)) is not None


def practice_entries(db: Session, owner_id: str) -> list[dict[str, object]]:
    rows = db.execute(
        select(Judgment, Item)
        .join(Item, Judgment.item_id == Item.id)
        .where(Judgment.owner_id == owner_id)
        .order_by(Judgment.created_at.desc())
    ).all()
    carries = {carry.item_id: carry for carry in db.scalars(select(Carry).where(Carry.owner_id == owner_id))}
    entries = []
    for judgment, item in rows:
        carry = carries.get(item.id)
        carried = None
        if carry is not None:
            carried = CARRY_OUTCOME_LABELS[carry.outcome]
        entries.append(
            {
                "kind": "practice",
                "slug": item.slug,
                "title": item.title,
                "repository": item.repository,
                "provenance": f"Historical change · {item.repository}",
                "outcome_type": "Recorded outcome",
                "call": DECISION_LABELS[judgment.decision],
                "outcome": item.outcome,
                "carried": carried,
                "url": f"/items/{item.slug}",
                "at": judgment.created_at.isoformat(),
            }
        )
    return entries


def sort_key(summary: dict[str, object]) -> str:
    return str(summary["last_activity"])


def started_summaries(loaded: list[LoadedInvestigation]) -> list[dict[str, object]]:
    summaries = [investigation_summary(entry) for entry in loaded if entry.started]
    return sorted(summaries, key=sort_key, reverse=True)


def case_entries(loaded: list[LoadedInvestigation], motif_names: dict[str, str]) -> list[dict[str, object]]:
    """Each authored case with this browser's latest started investigation of it, and how many came before."""
    entries = []
    for case in authored_cases():
        mine = [entry for entry in loaded if entry.case.key == case.key and entry.started]
        latest = None
        if mine:
            latest = investigation_summary(max(mine, key=last_moment))
        entries.append(
            {
                "key": case.key,
                "title": case.title,
                "purpose": case.purpose,
                "question": case.question,
                "provenance": case.provenance_label,
                "repository": case.repository,
                "language": case.language,
                "motif_name": motif_names[case.motif_key],
                "start_url": f"/investigate/{case.key}",
                "latest": latest,
                "investigation_count": len(mine),
            }
        )
    return entries


def first_settling_status(loaded: LoadedInvestigation, snapshot: str) -> str | None:
    for run in loaded.state.runs:
        if run.identity.snapshot != snapshot:
            continue
        reading = interpret(loaded.case, run.check, run.outcome)
        if reading.status != "unresolved":
            return reading.status
    return None


def investigation_patterns(loaded: list[LoadedInvestigation]) -> dict[str, object]:
    """Counts of what engineers did in investigations. Agreement is with one scoped run, and never a score."""
    started = [entry for entry in loaded if entry.started]
    predicted = [entry for entry in started if isinstance(entry.state.prediction, Prediction)]
    uncertain = [
        entry
        for entry in predicted
        if isinstance(entry.state.prediction, Prediction)
        and entry.case.prediction(entry.state.prediction.expectation).uncertain
    ]
    skipped = [entry for entry in started if entry.state.prediction is not None and entry.state.prediction.skipped]
    matched = 0
    differed = 0
    for entry in predicted:
        prediction = entry.state.prediction
        assert isinstance(prediction, Prediction)
        expects = entry.case.prediction(prediction.expectation).expects
        if expects is None:
            continue
        first = first_settling_status(entry, prediction.snapshot)
        if first is None:
            continue
        if first == expects:
            matched += 1
        else:
            differed += 1
    return {
        "investigation_count": len(started),
        "predictions": len(predicted),
        "uncertain": len(uncertain),
        "skipped": len(skipped),
        "revised": sum(bool(entry.state.revisions) for entry in started),
        "calls": sum(len(entry.state.decisions) for entry in started),
        "calls_needing_reaffirmation": sum(
            entry.state.latest_decision is not None and entry.state.call_covering(entry.current) is None
            for entry in started
        ),
        "kept": sum(len(entry.state.kept) for entry in started),
        "prediction_matched_first_settling_run": matched,
        "prediction_differed_from_first_settling_run": differed,
    }

