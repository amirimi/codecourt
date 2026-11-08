import pytest

from illustrator.domain.guardians import MAX_DRAWING_BYTES, guard, guard_drawing
from illustrator.domain.plan import Part, Text, Wire


def boxes(count: int) -> tuple[Part, ...]:
    return tuple(Part(id=f"p{index}", label=Text(words="Box", code=False), detail=None, after_call_detail=None) for index in range(count))


def test_the_shared_context_plan_passes_every_guardian(shared_plan):
    assert guard(shared_plan) == ()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda plan: plan.model_copy(update={"parts": boxes(16)}), "16 boxes, past the cap of 15"),
        (lambda plan: plan.model_copy(update={"wires": tuple(Wire(id=f"w{index}", source="r1", target="r2") for index in range(19))}), "19 wires, past the cap of 18"),
        (lambda plan: plan.model_copy(update={"scenes": (plan.scenes[0].model_copy(update={"steps": plan.scenes[0].steps * 3}),) + plan.scenes[1:]}), "9 steps in the scene before"),
        (lambda plan: plan.model_copy(update={"scenes": plan.scenes + (plan.scenes[2].model_copy(update={"key": "again"}),)}), "4 scenes, past the cap of 3"),
        (lambda plan: plan.model_copy(update={"parts": (plan.parts[0].model_copy(update={"label": Text(words="x" * 29, code=False)}),) + plan.parts[1:]}), f"label of r1, '{'x' * 29}', runs 29 characters, past the cap of 28. Cut it by 4 or more"),
        (lambda plan: plan.model_copy(update={"parts": (plan.parts[0].model_copy(update={"detail": Text(words="x" * 37, code=False)}),) + plan.parts[1:]}), f"detail of r1, '{'x' * 37}', runs 37 characters"),
        (lambda plan: plan.model_copy(update={"scenes": (plan.scenes[0].model_copy(update={"label": "y" * 33}),) + plan.scenes[1:]}), f"the label of the scene before, '{'y' * 33}', runs 33 characters, past the cap of 32. Cut it by 4 or more"),
    ],
)
def test_a_plan_one_step_past_a_cap_is_refused_and_the_cap_is_named(shared_plan, change, message):
    breaches = guard(change(shared_plan))
    assert any(message in breach for breach in breaches), breaches


def test_a_step_text_past_two_sentences_is_refused(shared_plan):
    scene = shared_plan.scenes[0]
    step = scene.steps[0].model_copy(update={"text": "It opens. It reads `ssl.create_default_context()`. It returns."})
    plan = shared_plan.model_copy(update={"scenes": (scene.model_copy(update={"steps": (step,) + scene.steps[1:]}),) + shared_plan.scenes[1:]})
    assert any("the text of step 1 of before runs 3 sentences, past the cap of 2" in breach for breach in guard(plan))


def test_a_step_that_lights_more_than_eight_boxes_is_refused(shared_plan):
    many = boxes(9)
    step = shared_plan.scenes[0].steps[0].model_copy(update={"lit": tuple(part.id for part in many)})
    scene = shared_plan.scenes[0].model_copy(update={"steps": (step,)})
    plan = shared_plan.model_copy(update={"parts": shared_plan.parts + many, "scenes": (scene,) + shared_plan.scenes[1:]})
    assert any("9 boxes in step 1 of before" in breach for breach in guard(plan))


def test_a_drawing_past_its_size_is_refused():
    assert guard_drawing("x" * MAX_DRAWING_BYTES) == ()
    assert "past the cap" in guard_drawing("x" * (MAX_DRAWING_BYTES + 1))[0]

