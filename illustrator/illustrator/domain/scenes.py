"""What each scene shows. A slot holding several parts shows the one its scene's steps touch, so the model never
writes a hide list. A part's after-call detail lights with it only in an after-call scene."""

from __future__ import annotations

from illustrator.domain.plan import Plan, Scene


AFTER = "-after"


def after_id(part_id: str) -> str:
    return f"{part_id}{AFTER}"


def touched(scene: Scene) -> frozenset[str]:
    return frozenset(name for step in scene.steps for name in (*step.lit, *step.warn))


def alternatives(plan: Plan) -> tuple[tuple[str, ...], ...]:
    return tuple(slot for row in plan.rows for slot in row.slots if len(slot) > 1)


def shown_in_slot(scene: Scene, slot: tuple[str, ...]) -> tuple[str, ...]:
    marks = touched(scene)
    return tuple(part for part in slot if part in marks)


def hidden(plan: Plan, scene: Scene) -> tuple[str, ...]:
    """What a scene hides: in every slot of alternatives, all but the one its steps touch. A hidden part takes its
    wires with it, or they would seem to join the part shown in its place."""
    hide: list[str] = []
    for slot in alternatives(plan):
        shown = shown_in_slot(scene, slot)
        hide.extend(part for part in slot if part not in shown)
    marks = touched(scene)
    loose = (wire.id for wire in plan.wires if wire.id not in marks and (wire.source in hide or wire.target in hide))
    return (*hide, *loose)


def with_details(plan: Plan, scene: Scene, names: tuple[str, ...]) -> tuple[str, ...]:
    """The parts a step names, plus each one's after-call detail when the scene comes after the call."""
    if scene.when == "before_call":
        return names
    detailed = {part.id for part in plan.parts if part.after_call_detail is not None}
    extra = tuple(after_id(name) for name in names if name in detailed)
    return names + extra
