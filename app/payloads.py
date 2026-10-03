from __future__ import annotations

from app.db import Carry, Item, Judgment, Motif
from app.filtering import ReviewScope
from app.patches import patch_summary
from app.review import (
    CARRY_OUTCOME_LABELS,
    CONFIDENCE_LABELS,
    DECISION_LABELS,
)


ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth")


def scope_payload(scope: ReviewScope, scoped_items: list[Item]) -> dict[str, object]:
    return {
        "query": scope.query_string,
        "active": scope.active,
        "item_count": len(scoped_items),
        "archive_url": scope.url("/archive"),
    }


def finding_payload(finding: dict[str, object]) -> dict[str, object]:
    """The reviewer findings a user sees before the call, without the outcome marker."""
    return {
        "key": finding["key"],
        "label": finding["label"],
        "detail": finding["detail"],
    }


def case_introduction(item: Item) -> dict[str, object]:
    """How every listing and the review page introduce a case, with nothing about its outcome.

    Written copy leads where the fixture has it. Otherwise the title, purpose and first topic stand in, and
    the background is left out rather than guessed.
    """
    summary = patch_summary(item.files)
    question = None
    heading = item.title
    situation = item.purpose
    area = item.topics[0]
    background = None
    if item.introduction is not None:
        question = item.introduction["question"]
        heading = question
        situation = item.introduction["situation"]
        area = item.introduction["area"]
        background = item.introduction["background"]
    return {
        "question": question,
        "heading": heading,
        "situation": situation,
        "area": area,
        "background": background,
        "language": item.language,
        "file_count": summary["file_count"],
        "changed_lines": int(summary["additions"]) + int(summary["deletions"]),
        "project": item.repository,
        "version_context": item.version_context,
        "original_title": item.title,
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
        "findings": [finding_payload(finding) for finding in item.findings],
        "silence": item.silence,
        "introduction": case_introduction(item),
        "context_cards": [
            {"key": card["key"], "label": card["label"]} for card in item.context_cards
        ],
        **patch_summary(item.files),
    }


def review_card_payload(item: Item, reviewed: bool) -> dict[str, object]:
    return {
        "slug": item.slug,
        "introduction": case_introduction(item),
        "reviewed": reviewed,
        "url": f"/items/{item.slug}",
    }


def judgment_payload(judgment: Judgment) -> dict[str, object]:
    return {
        "id": judgment.id,
        "decision": judgment.decision,
        "decision_label": DECISION_LABELS[judgment.decision],
        "reason": judgment.reason,
        "confidence": judgment.confidence,
        "confidence_label": (
            CONFIDENCE_LABELS[judgment.confidence] if judgment.confidence else None
        ),
        "findings_read": judgment.findings_read,
        "time_to_judgment_ms": judgment.time_to_judgment_ms,
        "opened_contexts": judgment.opened_contexts,
        "selected_lines": judgment.selected_lines,
    }


def motif_payload(motif: Motif) -> dict[str, object]:
    return {
        "key": motif.key,
        "name": motif.name,
        "move": motif.move,
        "move_note": motif.move_note,
        "command": motif.command,
        "hits": motif.hits,
    }


def carry_payload(carry: Carry | None) -> dict[str, object] | None:
    if carry is None:
        return None
    return {
        "motif_key": carry.motif_key,
        "motif_name": carry.motif.name,
        "outcome": carry.outcome,
        "outcome_label": CARRY_OUTCOME_LABELS[carry.outcome],
        "item_slug": carry.item.slug,
        "created_at": carry.created_at.isoformat(),
    }


def finding_note(item: Item, judgment: Judgment) -> str | None:
    """Name the finding the reviewer dismissed, when the item authored one."""
    named = item.diagnosis["finding"]
    if named is None:
        return None
    index = next(
        (position for position, finding in enumerate(item.findings) if finding["key"] == named),
        None,
    )
    if index is None:
        return None
    ordinal = ORDINALS[index]
    if not judgment.findings_read:
        return f"The machine reviewer named this in its {ordinal} finding, which you never opened."
    if judgment.decision == "merge":
        return f"The machine reviewer said this in its {ordinal} finding, which you read and dismissed."
    return f"The machine reviewer said this in its {ordinal} finding, and you acted on it."


def diagnosis_payload(item: Item, judgment: Judgment) -> dict[str, object] | None:
    """The reveal's reasoning section, which exists only when the reviewer wrote something."""
    if not judgment.reason:
        return None
    branch = item.diagnosis[judgment.decision]
    return {
        "reason": judgment.reason,
        "held": branch["held"],
        "missed": branch["missed"],
        "finding_note": finding_note(item, judgment),
    }
