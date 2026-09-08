from __future__ import annotations

from collections import defaultdict
from statistics import median

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.db import BrowserSession, Carry, Item, Judgment, Motif
from app.review import (
    CARRY_OUTCOME_LABELS,
    CONFIDENCE_LABELS,
    CONFIDENCE_LEVELS,
    DECISION_LABELS,
    DECISIONS,
    MINIMUM_RESPONSES_FOR_PERCENTAGES,
    matches_record,
    surfaced,
)


PROBLEM_CLASSIFICATIONS = ("defect", "rejected")


def judged_item_ids(db: Session, session_id: str) -> set[int]:
    return set(db.scalars(select(Judgment.item_id).where(Judgment.session_id == session_id)))


def response_counts(db: Session) -> dict[int, int]:
    rows = db.execute(
        select(Judgment.item_id, func.count(Judgment.id)).group_by(Judgment.item_id)
    ).all()
    return {item_id: count for item_id, count in rows}


def aggregate_for_item(db: Session, item_id: int) -> dict[str, object]:
    rows = db.execute(
        select(Judgment.decision, func.count(Judgment.id))
        .where(Judgment.item_id == item_id)
        .group_by(Judgment.decision)
    ).all()
    counts = {decision: 0 for decision in DECISIONS}
    counts.update({decision: count for decision, count in rows})
    total = sum(counts.values())
    enough_responses = total >= MINIMUM_RESPONSES_FOR_PERCENTAGES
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


def latest_carry(db: Session, session_id: str) -> Carry | None:
    return db.scalar(
        select(Carry)
        .where(Carry.session_id == session_id)
        .order_by(Carry.created_at.desc())
        .limit(1)
    )


def carries_by_motif(db: Session, session_id: str) -> dict[str, Carry]:
    rows = db.scalars(select(Carry).where(Carry.session_id == session_id))
    return {carry.motif_key: carry for carry in rows}


def tool_named_outcome(item: Item) -> bool:
    return any(finding["names_outcome"] for finding in item.findings)


def session_history(db: Session, session_id: str) -> list[tuple[Judgment, Item]]:
    return list(
        db.execute(
            select(Judgment, Item)
            .join(Item, Judgment.item_id == Item.id)
            .where(Judgment.session_id == session_id)
            .order_by(Judgment.created_at)
        )
    )


def clean_diff_precision(db: Session, history: list[tuple[Judgment, Item]]) -> dict[str, object] | None:
    """How often this browser blocks a change that shipped clean, against every other session."""
    clean = [judgment for judgment, item in history if item.classification == "clean"]
    if not clean:
        return None
    blocked = sum(surfaced(judgment.decision) for judgment in clean)
    enough = len(clean) >= MINIMUM_RESPONSES_FOR_PERCENTAGES
    if not enough:
        return {"blocked": blocked, "clean_count": len(clean), "enough": False, "personal": None, "median": None}
    rates = list(
        db.scalars(
            select(func.avg(case((Judgment.decision == "request_changes", 1.0), else_=0.0)))
            .join(Item, Judgment.item_id == Item.id)
            .where(Item.classification == "clean")
            .group_by(Judgment.session_id)
        )
    )
    return {
        "blocked": blocked,
        "clean_count": len(clean),
        "enough": True,
        "personal": round(100 * blocked / len(clean)),
        "median": round(100 * median(float(rate) for rate in rates)),
    }


def confidence_calibration(history: list[tuple[Judgment, Item]]) -> dict[str, object]:
    """Confidence against the later record, reported as counts until the sample earns a rate."""
    rows = []
    total = 0
    for level in CONFIDENCE_LEVELS:
        calls = [
            (judgment, item)
            for judgment, item in history
            if judgment.confidence == level and matches_record(item.classification, judgment.decision) is not None
        ]
        matched = sum(matches_record(item.classification, judgment.decision) for judgment, item in calls)
        total += len(calls)
        rows.append(
            {
                "level": level,
                "label": CONFIDENCE_LABELS[level],
                "calls": len(calls),
                "matched": matched,
            }
        )
    return {
        "levels": rows,
        "call_count": total,
        "enough": total >= MINIMUM_RESPONSES_FOR_PERCENTAGES,
    }


def motif_rows(history: list[tuple[Judgment, Item]]) -> list[dict[str, object]]:
    """One row per motif met on a change that carried a real problem."""
    by_motif: dict[str, list[Judgment]] = defaultdict(list)
    names: dict[str, str] = {}
    for judgment, item in history:
        if item.classification not in PROBLEM_CLASSIFICATIONS:
            continue
        by_motif[item.motif_key].append(judgment)
        names[item.motif_key] = item.motif.name

    rows = []
    for key, judgments in by_motif.items():
        observations = len(judgments)
        rows.append(
            {
                "motif_key": key,
                "name": names[key],
                "surfaced": sum(surfaced(judgment.decision) for judgment in judgments),
                "observations": observations,
                "enough": observations >= 2,
            }
        )
    return sorted(rows, key=lambda row: row["name"])


def motif_history(db: Session, session_id: str, motif_key: str) -> dict[str, int]:
    """How often this browser has met one motif, and how often it blocked."""
    rows = list(
        db.execute(
            select(Judgment.decision)
            .join(Item, Judgment.item_id == Item.id)
            .where(Judgment.session_id == session_id, Item.motif_key == motif_key)
        ).scalars()
    )
    return {
        "observations": len(rows),
        "surfaced": sum(surfaced(decision) for decision in rows),
    }


def patterns_summary(db: Session, session_id: str) -> dict[str, object]:
    history = session_history(db, session_id)
    carries = carries_by_motif(db, session_id)
    motifs = list(db.scalars(select(Motif).order_by(Motif.sort_order)))
    met = {item.motif_key for _, item in history}

    carried = []
    for motif in motifs:
        if motif.key not in met and motif.key not in carries:
            continue
        carry = carries.get(motif.key)
        carried.append(
            {
                "motif_key": motif.key,
                "name": motif.name,
                "outcome": carry.outcome if carry else None,
                "outcome_label": CARRY_OUTCOME_LABELS[carry.outcome] if carry else "Not yet carried",
            }
        )

    return {
        "history_count": len(history),
        "carried": carried,
        "carry_count": sum(carry.outcome != "not_now" for carry in carries.values()),
        "found_count": sum(carry.outcome == "found" for carry in carries.values()),
        "motif_count": len(motifs),
        "motifs": motif_rows(history),
        "precision": clean_diff_precision(db, history),
        "confidence": confidence_calibration(history),
    }


def cohort_history(db: Session, cohort: str) -> list[tuple[Judgment, Item]]:
    return list(
        db.execute(
            select(Judgment, Item)
            .join(Item, Judgment.item_id == Item.id)
            .join(BrowserSession, Judgment.session_id == BrowserSession.id)
            .where(BrowserSession.cohort == cohort)
            .order_by(Judgment.created_at)
        )
    )


def coverage_counts(history: list[tuple[Judgment, Item]]) -> dict[str, int]:
    """Where a real problem was caught, split by whether the tool or the human named it."""
    counts = {"both": 0, "tool_only": 0, "humans_only": 0, "neither": 0}
    problem_calls = 0
    for judgment, item in history:
        if item.classification not in PROBLEM_CLASSIFICATIONS:
            continue
        problem_calls += 1
        by_tool = tool_named_outcome(item)
        by_human = surfaced(judgment.decision)
        if by_tool and by_human:
            counts["both"] += 1
        elif by_tool:
            counts["tool_only"] += 1
        elif by_human:
            counts["humans_only"] += 1
        else:
            counts["neither"] += 1
    return {**counts, "problem_calls": problem_calls}


def cohort_motif_rows(history: list[tuple[Judgment, Item]], engineer_count: int) -> list[dict[str, object]]:
    by_motif: dict[str, list[tuple[Judgment, Item]]] = defaultdict(list)
    for judgment, item in history:
        if item.classification not in PROBLEM_CLASSIFICATIONS:
            continue
        by_motif[item.motif_key].append((judgment, item))

    rows = []
    for key, calls in by_motif.items():
        missing_engineers = {
            judgment.session_id for judgment, _ in calls if not surfaced(judgment.decision)
        }
        rows.append(
            {
                "motif_key": key,
                "name": calls[0][1].motif.name,
                "surfaced": sum(surfaced(judgment.decision) for judgment, _ in calls),
                "observations": len(calls),
                "engineers_missing": len(missing_engineers),
                "engineer_count": engineer_count,
            }
        )
    return sorted(rows, key=lambda row: row["surfaced"] / row["observations"])


def team_summary(db: Session, cohort: str, name: str) -> dict[str, object]:
    history = cohort_history(db, cohort)
    engineer_count = db.scalar(
        select(func.count()).select_from(BrowserSession).where(BrowserSession.cohort == cohort)
    )
    clean_calls = [
        judgment for judgment, item in history if item.classification == "clean"
    ]
    blocked = sum(surfaced(judgment.decision) for judgment in clean_calls)
    since = history[0][0].created_at if history else None
    return {
        "name": name,
        "engineer_count": engineer_count,
        "call_count": len(history),
        "since": since.strftime("%B %Y") if since else None,
        "coverage": coverage_counts(history),
        "motifs": cohort_motif_rows(history, engineer_count),
        "clean_precision": {
            "blocked": blocked,
            "clean_calls": len(clean_calls),
            "rate": (
                round(100 * blocked / len(clean_calls))
                if len(clean_calls) >= MINIMUM_RESPONSES_FOR_PERCENTAGES
                else None
            ),
        },
    }
