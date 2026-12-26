import json

import pytest

from illustrator.adapters.brackets import closed, mended
from illustrator.domain.plan import PlanAnswer
from tests.conftest import recorded_plan


@pytest.mark.parametrize(
    ("text", "whole"),
    [
        ('{"a": [1]', '{"a": [1]}'),
        ('{"a": [{"b": 1]}', '{"a": [{"b": 1}]}'),
        ('[{"a": "]}"}', '[{"a": "]}"}]'),
        ('{"a": "say \\"{\\""', '{"a": "say \\"{\\""}'),
        ('{"a": [1]}', '{"a": [1]}'),
    ],
)
def test_only_missing_brackets_are_added(text, whole):
    assert closed(text) == whole
    json.loads(whole)


def test_a_plan_that_came_as_text_without_its_last_brace_is_whole_again():
    plan = recorded_plan("shared-ssl-context")
    raw = json.dumps({"kind": "plan", "plan": plan.model_dump_json()[:-1], "undrawn": None})
    whole = mended(raw, PlanAnswer)
    assert whole is not None
    assert PlanAnswer.model_validate_json(whole).plan == plan


@pytest.mark.parametrize("raw", ['{"kind": "perhaps"}', '{"kind": "plan", "plan": "a box and a wire"}', '{"kind": "plan", "plan": "{\\"layout\\": }"}', "not json"])
def test_a_reply_that_brackets_cannot_mend_stays_broken(raw):
    assert mended(raw, PlanAnswer) is None
