import pytest

from illustrator.domain.checks import check
from illustrator.domain.plan import Cite, Text


def first_part(plan, **update):
    return plan.model_copy(update={"parts": (plan.parts[0].model_copy(update=update),) + plan.parts[1:]})


def step_of(plan, scene_index, step_index, **update):
    scene = plan.scenes[scene_index]
    steps = list(scene.steps)
    steps[step_index] = steps[step_index].model_copy(update=update)
    scenes = list(plan.scenes)
    scenes[scene_index] = scene.model_copy(update={"steps": tuple(steps)})
    return plan.model_copy(update={"scenes": tuple(scenes)})


def test_the_shared_context_plan_passes_every_check(repository, shared_plan):
    assert check(shared_plan, repository.read_case("shared-ssl-context")) == ()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda plan: first_part(plan, detail=Text(words="requests.load_cert_chain()", code=True)), "R2: the detail of r1"),
        (lambda plan: step_of(plan, 0, 0, warn=("server",)), "R6: step 1 of before marks"),
        (lambda plan: step_of(plan, 2, 0, title=plan.scenes[1].steps[0].text[:20]), "R6: the after-call step title"),
        (lambda plan: plan.model_copy(update={"scenes": plan.scenes[:2] + (plan.scenes[2].model_copy(update={"label": plan.scenes[0].label}),)}), "R6: the after-call scene label"),
        (lambda plan: step_of(plan, 1, 0, cite=Cite(path="src/requests/adapters.py", side="new", view=None, text="nowhere()")), "R7: step 1 of after cites 'nowhere()'"),
        (lambda plan: step_of(plan, 1, 0, lit=(), warn=()), "R7: step 1 of after lights nothing"),
        (lambda plan: step_of(plan, 0, 1, lit=("ctx-own", "ctx-shared")), "R5: the scene before must touch exactly one"),
        (lambda plan: plan.model_copy(update={"scenes": plan.scenes[1:]}), "R5: the before-call scenes are ['after']"),
        (lambda plan: step_of(plan, 0, 0, lit=("ghost",)), "ids: step 1 of before names ghost"),
        (lambda plan: plan.model_copy(update={"scenes": plan.scenes[:2] + (plan.scenes[2].model_copy(update={"event": 9}),)}), "events: the after-call scene certificate names no Unwind event"),
        (lambda plan: plan.model_copy(update={"rows": (plan.rows[0].model_copy(update={"slots": (("r1",), ("r2",), ("adapter",), ("urllib3",))}),) + plan.rows[3:]}), "fit: row 1 holds 4 slots"),
    ],
)
def test_a_plan_that_breaks_a_checked_rule_is_refused_with_the_rule_named(repository, shared_plan, change, message):
    failures = check(change(shared_plan), repository.read_case("shared-ssl-context"))
    assert any(message in failure for failure in failures), failures
