"""Guardians: hard caps on every plan, whatever the rules of thumb say, so no drawing grows overdetailed. The model
sees each cap in the plan's schema, and code checks them again before any rule check or review runs."""

from __future__ import annotations

import re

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
MAX_STEP_SENTENCES = 2
INLINE_CODE = re.compile(r"`[^`]*`")
SENTENCE_END = re.compile(r"[.?!](?=\s+[A-Z`])")
MAX_SCENE_LABEL = 32
MAX_DRAWING_LABEL = 120
MAX_DRAWING_BYTES = 24_000
CUT_MARGIN = 3


def over(count: int, cap: int, what: str) -> tuple[str, ...]:
    if count <= cap:
        return ()
    return (f"guardian: {count} {what}, past the cap of {cap}",)


def cut_by(words: str, limit: int) -> int:
    """How many characters to cut so the text lands a margin under its limit, since the model miscounts."""
    return len(words) - limit + CUT_MARGIN


def words_over(words: str, cap: int, where: str) -> tuple[str, ...]:
    if len(words) <= cap:
        return ()
    return (f"guardian: {where}, '{words}', runs {len(words)} characters, past the cap of {cap}. Cut it by {cut_by(words, cap)} or more",)


def sentences(text: str) -> int:
    """Sentences as CodeCourt's fixture check counts them: a stop before a space and a capital or a backtick, outside
    inline code."""
    return len(SENTENCE_END.findall(INLINE_CODE.sub("code", text.strip()))) + 1


def sentences_over(text: str, cap: int, where: str) -> tuple[str, ...]:
    count = sentences(text)
    if count <= cap:
        return ()
    return (f"guardian: {where} runs {count} sentences, past the cap of {cap}. Join or drop sentences",)


def text_over(text: Text | None, cap: int, where: str) -> tuple[str, ...]:
    if text is None:
        return ()
    return words_over(text.words, cap, where)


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
        breaches += words_over(scene.label, MAX_SCENE_LABEL, f"the label of the scene {scene.key}")
        for number, step in enumerate(scene.steps, start=1):
            touched = boxes & (set(step.lit) | set(step.warn))
            breaches += over(len(touched), MAX_BOXES_PER_STEP, f"boxes in step {number} of {scene.key}")
            breaches += words_over(step.title, MAX_STEP_TITLE, f"the title of step {number} of {scene.key}")
            breaches += words_over(step.text, MAX_STEP_TEXT, f"the text of step {number} of {scene.key}")
            breaches += sentences_over(step.text, MAX_STEP_SENTENCES, f"the text of step {number} of {scene.key}")
    return breaches


def guard(plan: Plan) -> tuple[str, ...]:
    """Every cap the plan passes, each named, or nothing when the plan stays within them all."""
    breaches = guard_parts(plan) + guard_scenes(plan)
    breaches += words_over(plan.label, MAX_DRAWING_LABEL, "the drawing's label")
    return breaches


def guard_drawing(svg: str) -> tuple[str, ...]:
    size = len(svg.encode())
    if size <= MAX_DRAWING_BYTES:
        return ()
    return (f"guardian: the drawing is {size} bytes, past the cap of {MAX_DRAWING_BYTES}",)
