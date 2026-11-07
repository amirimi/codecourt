"""Guardians: hard caps on every plan, whatever the rules of thumb say, so no drawing grows overdetailed. The model
sees each cap in the plan's schema, and code checks them again before any rule check or review runs."""

from __future__ import annotations

from illustrator.domain.plan import Plan, Text


MAX_BOXES = 15
MAX_WIRES = 18
MAX_SCENES = 3
MAX_AFTER_CALL_SCENES = 1
MAX_STEPS_PER_SCENE = 6
MAX_STEPS = 15
MAX_BOXES_PER_STEP = 8
MAX_LABEL = 28
MAX_DETAIL = 36
MAX_STEP_TITLE = 60
MAX_STEP_TEXT = 160
MAX_SCENE_LABEL = 32
MAX_DRAWING_LABEL = 120
MAX_DRAWING_BYTES = 24_000


def over(count: int, cap: int, what: str) -> tuple[str, ...]:
    if count <= cap:
        return ()
    return (f"guardian: {count} {what}, past the cap of {cap}",)


def text_over(text: Text | None, cap: int, where: str) -> tuple[str, ...]:
    if text is None or len(text.words) <= cap:
        return ()
    return (f"guardian: {where} runs {len(text.words)} characters, past the cap of {cap}",)


def guard_parts(plan: Plan) -> tuple[str, ...]:
    breaches = over(len(plan.parts), MAX_BOXES, "boxes") + over(len(plan.wires), MAX_WIRES, "wires")
    for part in plan.parts:
        breaches += text_over(part.label, MAX_LABEL, f"the label of {part.id}")
        breaches += text_over(part.detail, MAX_DETAIL, f"the detail of {part.id}")
        breaches += text_over(part.after_call_detail, MAX_DETAIL, f"the after-call detail of {part.id}")
    return breaches


def guard_scenes(plan: Plan) -> tuple[str, ...]:
    after_call = [scene for scene in plan.scenes if scene.when == "after_call"]
    breaches = over(len(plan.scenes), MAX_SCENES, "scenes") + over(len(after_call), MAX_AFTER_CALL_SCENES, "after-call scenes")
    breaches += over(sum(len(scene.steps) for scene in plan.scenes), MAX_STEPS, "steps in the drawing")
    boxes = {part.id for part in plan.parts}
    for scene in plan.scenes:
        breaches += over(len(scene.steps), MAX_STEPS_PER_SCENE, f"steps in the scene {scene.key}")
        if len(scene.label) > MAX_SCENE_LABEL:
            breaches += (f"guardian: the label of the scene {scene.key} runs past {MAX_SCENE_LABEL} characters",)
        for number, step in enumerate(scene.steps, start=1):
            touched = boxes & (set(step.lit) | set(step.warn))
            breaches += over(len(touched), MAX_BOXES_PER_STEP, f"boxes in step {number} of {scene.key}")
            if len(step.title) > MAX_STEP_TITLE:
                breaches += (f"guardian: the title of step {number} of {scene.key} runs past {MAX_STEP_TITLE} characters",)
            if len(step.text) > MAX_STEP_TEXT:
                breaches += (f"guardian: the text of step {number} of {scene.key} runs past {MAX_STEP_TEXT} characters",)
    return breaches


def guard(plan: Plan) -> tuple[str, ...]:
    """Every cap the plan passes, each named, or nothing when the plan stays within them all."""
    breaches = guard_parts(plan) + guard_scenes(plan)
    if len(plan.label) > MAX_DRAWING_LABEL:
        breaches += (f"guardian: the drawing's label runs past {MAX_DRAWING_LABEL} characters",)
    return breaches


def guard_drawing(svg: str) -> tuple[str, ...]:
    size = len(svg.encode())
    if size <= MAX_DRAWING_BYTES:
        return ()
    return (f"guardian: the drawing is {size} bytes, past the cap of {MAX_DRAWING_BYTES}",)
