"""The rules a program can check, each failure tagged with the rule it breaks. Guardians run first, so these never
see an overdetailed plan."""

from __future__ import annotations

from illustrator.domain.case import Case
from illustrator.domain.plan import Plan, Text
from illustrator.domain.scenes import AFTER, alternatives, shown_in_slot


CHECKED_RULES = frozenset({"R2", "R5", "R6", "R7"})
BEFORE_CALL_KEYS = ("before", "after")
FLOW_ROWS = 7
FLOW_SLOTS = 3
TIMELINE_LANES = 4
TIMELINE_MOMENTS = 8


def check_ids(plan: Plan) -> tuple[str, ...]:
    """Every id is declared once, placed once and named only where it exists."""
    failures: list[str] = []
    parts = [part.id for part in plan.parts]
    wires = [wire.id for wire in plan.wires]
    names = parts + wires
    repeated = sorted({name for name in names if names.count(name) > 1})
    failures.extend(f"ids: {name} names two parts or wires" for name in repeated)
    failures.extend(f"ids: {name} ends with {AFTER}, which the page keeps for after-call details" for name in names if name.endswith(AFTER))
    placed = [name for row in plan.rows for slot in row.slots for name in slot]
    failures.extend(f"ids: the box {name} sits in no slot" for name in parts if name not in placed)
    failures.extend(f"ids: a slot names {name}, which is no box" for name in placed if name not in parts)
    failures.extend(f"ids: the box {name} sits in two slots" for name in sorted({name for name in placed if placed.count(name) > 1}))
    for wire in plan.wires:
        failures.extend(f"ids: the wire {wire.id} joins {end}, which is no box" for end in (wire.source, wire.target) if end not in parts)
    known = set(names)
    for scene in plan.scenes:
        for number, step in enumerate(scene.steps, start=1):
            failures.extend(f"ids: step {number} of {scene.key} names {name}, which is no box or wire" for name in (*step.lit, *step.warn) if name not in known)
    return tuple(failures)


def code_texts(plan: Plan) -> tuple[tuple[str, Text], ...]:
    texts: list[tuple[str, Text]] = []
    for part in plan.parts:
        for where, text in (("label", part.label), ("detail", part.detail), ("after-call detail", part.after_call_detail)):
            if text is not None and text.code:
                texts.append((f"the {where} of {part.id}", text))
    return tuple(texts)


def check_real_names(plan: Plan, case: Case) -> tuple[str, ...]:
    """R2: every code label appears exactly as written inside one line the case shows."""
    shown = case.shown_lines()
    return tuple(
        f"R2: {where} says {text.words!r}, which no line of the case shows"
        for where, text in code_texts(plan)
        if not any(text.words in line for line in shown)
    )


def check_two_before_call_scenes(plan: Plan) -> tuple[str, ...]:
    """R5: two before-call scenes keyed before and after, each showing exactly one part of every slot of alternatives."""
    keys = tuple(scene.key for scene in plan.scenes if scene.when == "before_call")
    failures: list[str] = []
    if sorted(keys) != sorted(BEFORE_CALL_KEYS):
        failures.append(f"R5: the before-call scenes are {list(keys)}, and they must be exactly before and after")
    for scene in plan.scenes:
        for slot in alternatives(plan):
            if len(shown_in_slot(scene, slot)) != 1:
                failures.append(f"R5: the scene {scene.key} must touch exactly one of {list(slot)}, which share a slot")
    return tuple(failures)


def check_nothing_fails_early(plan: Plan) -> tuple[str, ...]:
    """R6: no before-call step marks a part failing."""
    return tuple(
        f"R6: step {number} of {scene.key} marks {list(step.warn)} failing before the call"
        for scene in plan.scenes
        if scene.when == "before_call"
        for number, step in enumerate(scene.steps, start=1)
        if step.warn
    )


def before_call_text(plan: Plan, case: Case) -> str:
    """Everything the page shows before the call: the case, the code, and the drawing's before-call words."""
    texts = [plan.label, case.title, case.situation, case.question]
    texts += [f"{direction.label}\n{direction.detail}" for direction in case.directions]
    texts += [changed.diff for changed in case.files]
    texts += ["\n".join(view.lines) for view in case.views]
    texts += [part.label.words for part in plan.parts]
    texts += [part.detail.words for part in plan.parts if part.detail is not None]
    for scene in plan.scenes:
        if scene.when == "before_call":
            texts.append(scene.label)
            texts += [f"{step.title}\n{step.text}" for step in scene.steps]
    return "\n".join(texts)


def check_after_call_words_stay_hidden(plan: Plan, case: Case) -> tuple[str, ...]:
    """R6: an after-call scene's label and step titles appear nowhere before the call, as LiCode's page requires."""
    shown = before_call_text(plan, case)
    failures: list[str] = []
    for scene in plan.scenes:
        if scene.when != "after_call":
            continue
        if scene.label in shown:
            failures.append(f"R6: the after-call scene label '{scene.label}' also appears before the call. Give it words the learner has not seen.")
        for number, step in enumerate(scene.steps, start=1):
            if step.title in shown:
                failures.append(f"R6: the after-call step title '{step.title}' of step {number} also appears before the call. Give it words the learner has not seen.")
    return tuple(failures)


def check_one_line_per_step(plan: Plan, case: Case) -> tuple[str, ...]:
    """R7: every step cites one line a learner can read, and lights or marks something."""
    failures: list[str] = []
    for scene in plan.scenes:
        if not scene.steps:
            failures.append(f"R7: the scene {scene.key} has no steps")
        for number, step in enumerate(scene.steps, start=1):
            problem = case.resolve(step.cite)
            if problem is not None:
                failures.append(f"R7: step {number} of {scene.key} {problem}")
            if not step.lit and not step.warn:
                failures.append(f"R7: step {number} of {scene.key} lights nothing")
    return tuple(failures)


def check_events(plan: Plan, case: Case) -> tuple[str, ...]:
    failures: list[str] = []
    named: list[int] = []
    for scene in plan.scenes:
        if scene.when == "before_call" and scene.event is not None:
            failures.append(f"events: the before-call scene {scene.key} names an Unwind event")
        if scene.when == "after_call":
            if scene.event is None or not 1 <= scene.event <= len(case.events):
                failures.append(f"events: the after-call scene {scene.key} names no Unwind event of this case")
            else:
                named.append(scene.event)
    if len(named) != len(set(named)):
        failures.append("events: two after-call scenes name the same Unwind event")
    return tuple(failures)


def check_flow(plan: Plan) -> tuple[str, ...]:
    failures: list[str] = []
    if len(plan.rows) > FLOW_ROWS:
        failures.append(f"fit: a flow holds at most {FLOW_ROWS} rows, and this one has {len(plan.rows)}")
    for index, row in enumerate(plan.rows, start=1):
        if len(row.slots) > FLOW_SLOTS:
            failures.append(f"fit: row {index} holds {len(row.slots)} slots, past the {FLOW_SLOTS} a flow allows")
        if any(not slot for slot in row.slots):
            failures.append(f"fit: row {index} of a flow has an empty slot")
    return tuple(failures)


def check_timeline(plan: Plan) -> tuple[str, ...]:
    failures: list[str] = []
    lanes = plan.rows[0].slots
    if len(lanes) > TIMELINE_LANES:
        failures.append(f"fit: a timeline holds at most {TIMELINE_LANES} lanes, and this one has {len(lanes)}")
    if any(not slot for slot in lanes):
        failures.append("fit: the first row of a timeline names every lane")
    if len(plan.rows) - 1 > TIMELINE_MOMENTS:
        failures.append(f"fit: a timeline holds at most {TIMELINE_MOMENTS} moments, and this one has {len(plan.rows) - 1}")
    if any(len(row.slots) != len(lanes) for row in plan.rows):
        failures.append("fit: every row of a timeline holds one slot per lane")
    return tuple(failures)


def check_fit(plan: Plan) -> tuple[str, ...]:
    """The rows fit their layout: a flow holds at most 7 rows of 3 slots, and a timeline at most 4 lanes and 8 moments
    under its row of lanes."""
    if not plan.rows:
        return ("fit: the plan has no rows",)
    match plan.layout:
        case "flow":
            return check_flow(plan)
        case "timeline":
            return check_timeline(plan)


def check(plan: Plan, case: Case) -> tuple[str, ...]:
    """Every failure of the checked rules, the ids and the layout's shape, or nothing when the plan passes."""
    return (
        check_ids(plan)
        + check_fit(plan)
        + check_real_names(plan, case)
        + check_two_before_call_scenes(plan)
        + check_nothing_fails_early(plan)
        + check_after_call_words_stay_hidden(plan, case)
        + check_one_line_per_step(plan, case)
        + check_events(plan, case)
    )
