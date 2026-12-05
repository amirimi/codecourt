"""L0: the adapter's capacity, and the reason a plan comes back unrendered (section 10, "The adapter").
"""

from __future__ import annotations

from curator.domain import code_shape
from curator.domain.contracts import Capacity, Evidence, GateResult, JourneyPlan, UnrenderedReason
from curator.domain.evidence_text import excerpt_text
from curator.domain.gates.context import GateContext, entry_quote_refs, verdict
from curator.domain.plan_reading import AFTER_PHASES, code_exhibits, view_exhibits


def excerpt_lines(text: str | None) -> int:
    if text is None:
        return 0
    return len(text.splitlines())


def size_problem(plan: JourneyPlan, evidence: Evidence, capacity: Capacity) -> str | None:
    code = code_exhibits(plan, evidence)
    views = view_exhibits(plan, evidence)
    if len(code) > capacity.files:
        return f"{len(code)} files, past {capacity.files}"
    shown_views = len(views) + len(entry_quote_refs(plan))
    if shown_views > capacity.views:
        return f"{shown_views} views, past {capacity.views}"
    changed = 0
    for excerpt in code:
        before = ""
        if excerpt.before is not None:
            before = excerpt_text(evidence, excerpt.before) or ""
            if excerpt_lines(before) > capacity.excerpt_lines:
                return f"{excerpt.path} runs past {capacity.excerpt_lines} lines"
        after = excerpt_text(evidence, excerpt.after) or ""
        if excerpt_lines(after) > capacity.excerpt_lines:
            return f"{excerpt.path} runs past {capacity.excerpt_lines} lines"
        changed += code_shape.changed_line_count(before, after)
    if changed > capacity.changed_lines:
        return f"the diff changes {changed} lines, past {capacity.changed_lines}"
    for excerpt in views:
        if excerpt_lines(excerpt_text(evidence, excerpt.after)) > capacity.view_lines:
            return f"the view of {excerpt.path} runs past {capacity.view_lines} lines"
    return None


def capacity_problem(plan: JourneyPlan, evidence: Evidence, capacity: Capacity) -> tuple[UnrenderedReason, str] | None:
    """Why a plan that passed its gates cannot be shown in this format, or None when it fits."""
    count = len(plan.decisions)
    if count not in capacity.decisions:
        if count == 0:
            return ("no_decision", "the plan holds no decision")
        return ("several_decisions", f"the plan holds {count} decisions")
    for decision in plan.decisions:
        roles = sorted(option.role for option in decision.options)
        mapped = len(set(roles)) == len(roles) and set(roles) <= set(capacity.roles) and set(capacity.required_roles) <= set(roles)
        if len(decision.options) not in capacity.options_per_decision or not mapped:
            return ("options_do_not_map", f"{decision.id} offers {', '.join(roles)}")
    size = size_problem(plan, evidence, capacity)
    if size is not None:
        return ("over_capacity", size)
    for beat in plan.beats:
        if beat.phase not in AFTER_PHASES:
            continue
        event = None
        if beat.event is not None:
            event = evidence.episode.event(beat.event)
        if event is None:
            return ("event_kind_unsupported", f"{beat.id} tells no event")
        if event.kind not in capacity.events:
            return ("event_kind_unsupported", f"{beat.id} tells a {event.kind} event")
    return None


def gate_l0(context: GateContext) -> GateResult:
    problem = capacity_problem(context.plan, context.evidence, context.capacity)
    if problem is None:
        return verdict("L0", [])
    reason, detail = problem
    return verdict("L0", [f"{reason}: {detail}"])
