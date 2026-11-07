import pytest
import yaml

from illustrator.services.write import CaseFileError, written_case
from tests.conftest import recorded_plan
from tests.fakes import unillustrated


def removed(written: str, original: str) -> str:
    original_lines = original.splitlines()
    kept = [line for line in written.splitlines() if line in original_lines]
    return "\n".join(kept) + "\n"


@pytest.mark.parametrize("key", ["netrc-hostname-lookup", "redirect-auth-root-uri", "fire-and-forget-audit", "taskgroup-batch"])
def test_writing_a_case_changes_only_the_block_and_the_scene_line(repository, key):
    original = unillustrated(repository.case_yaml(key))
    plan = recorded_plan("shared-ssl-context")
    scenes = tuple(scene.model_copy(update={"event": 1}) if scene.when == "after_call" else scene for scene in plan.scenes)
    plan = plan.model_copy(update={"scenes": scenes})
    written = written_case(original, plan)
    added = [line for line in written.splitlines() if line not in original.splitlines()]
    block = [line for line in added if line != "  scene: certificate"]
    assert removed(written, original) == original
    assert len(added) - len(block) == 1
    assert yaml.safe_load(written)["unwind"][0]["scene"] == "certificate"
    assert yaml.safe_load(written)["illustration"]["file"] == "illustration.svg"


def test_the_written_block_matches_the_drawing_on_main(repository):
    on_main = repository.case_yaml("shared-ssl-context")
    written = written_case(unillustrated(on_main), recorded_plan("shared-ssl-context"))
    ours = yaml.safe_load(written)
    theirs = yaml.safe_load(on_main)
    assert [event.get("scene") for event in ours["unwind"]] == [event.get("scene") for event in theirs["unwind"]]
    assert [scene["hide"] for scene in ours["illustration"]["scenes"]] == [scene["hide"] for scene in theirs["illustration"]["scenes"]]
    assert [[step["cite"] for step in scene["steps"]] for scene in ours["illustration"]["scenes"]] == [
        [step["cite"] for step in scene["steps"]] for scene in theirs["illustration"]["scenes"]
    ]


def test_a_case_that_already_declares_a_drawing_is_refused(repository):
    with pytest.raises(CaseFileError, match="already declares"):
        written_case(repository.case_yaml("shared-ssl-context"), recorded_plan("shared-ssl-context"))
