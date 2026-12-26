import re
from pathlib import Path

import yaml

from illustrator.domain.scenes import AFTER, hidden, with_details
from illustrator.layout.draw import draw, fits
from illustrator.layout.geometry import place
from illustrator.layout.route import routes
from tests.conftest import recorded_plan


GOLDEN = Path(__file__).parent / "golden"
DETAIL_ON_MAIN = {"r1-cert": f"r1{AFTER}", "ctx-cert": f"ctx-shared{AFTER}", "server-cert": f"server{AFTER}"}


def normal(names):
    return sorted(DETAIL_ON_MAIN.get(name, name) for name in names)


def test_the_flow_layout_draws_the_shared_context_plan_as_its_golden_file(shared_plan):
    assert fits(shared_plan) == ()
    assert draw(shared_plan) == (GOLDEN / "shared-ssl-context.svg").read_text()


def test_the_drawing_has_the_same_parts_wires_scenes_and_failing_parts_as_the_one_on_main(repository, shared_plan):
    folder = repository.folder("shared-ssl-context")
    main_ids = set(re.findall(r'id="([^"]+)"', (folder / "illustration.svg").read_text()))
    drawn_ids = set(re.findall(r'id="([^"]+)"', draw(shared_plan)))
    assert drawn_ids == {DETAIL_ON_MAIN.get(name, name) for name in main_ids}
    main_scenes = yaml.safe_load((folder / "case.yaml").read_text())["illustration"]["scenes"]
    assert [scene.key for scene in shared_plan.scenes] == [scene["key"] for scene in main_scenes]
    for scene, main in zip(shared_plan.scenes, main_scenes, strict=True):
        assert list(hidden(shared_plan, scene)) == main["hide"]
        for step, main_step in zip(scene.steps, main["steps"], strict=True):
            assert normal(with_details(shared_plan, scene, step.lit)) == normal(main_step["lit"])
            assert normal(with_details(shared_plan, scene, step.warn)) == normal(main_step.get("warn", []))


def test_the_timeline_layout_draws_its_recorded_plan_as_its_golden_file():
    plan = recorded_plan("shutdown-before-cleanup")
    assert fits(plan) == ()
    assert draw(plan) == (GOLDEN / "shutdown-before-cleanup.svg").read_text()


def test_text_too_wide_for_its_slot_is_refused(shared_plan):
    first = shared_plan.parts[0].model_copy(update={"detail": shared_plan.parts[0].detail.model_copy(update={"words": "x" * 30})})
    plan = shared_plan.model_copy(update={"parts": (first,) + shared_plan.parts[1:]})
    assert any(f"fit: the detail of r1, '{'x' * 30}', needs 30 characters, and its slot holds" in failure and "Cut it by" in failure for failure in fits(plan))


def test_a_hidden_part_takes_its_wires_with_it(shared_plan):
    for scene in shared_plan.scenes:
        hide = hidden(shared_plan, scene)
        lit = {name for step in scene.steps for name in (*step.lit, *step.warn)}
        for wire in shared_plan.wires:
            if wire.source in hide or wire.target in hide:
                assert wire.id in hide or wire.id in lit


def test_a_timeline_wire_runs_straight_past_the_boxes_in_its_lane():
    plan = recorded_plan("shutdown-before-cleanup")
    assert {len(way) for way in routes(plan, place(plan, centred=False)).values()} == {2}
