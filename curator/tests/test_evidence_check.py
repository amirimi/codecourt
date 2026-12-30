"""The tests-tier evidence check, on results recorded as the case writer records them: what counts as a different
result on the two sides of a change."""

import hashlib
import json
from pathlib import Path

import pytest

from curator.adapters.codecourt_case import recorded_result
from curator.adapters.evidence_check import run
from curator.domain.contracts import Observation

TARGET = "tests/test_cache.py::test_limit"
SHOWN = "limit = 5\n"
Result = tuple[str, str | None, str | None]
PASSED: Result = ("passed", None, None)
NOT_FALSE: Result = ("failed", "AssertionError", "assert True is False")
NOT_TRUE: Result = ("failed", "AssertionError", "assert False is True")
WRONG_TYPE: Result = ("failed", "TypeError", "unhashable type: 'list'")


def side(result: Result) -> dict:
    outcome, exception, detail = result
    observation = Observation(
        id="ob_1", probe_id="pt_1", revision="r", outcome=outcome, value=None, exception=exception, detail=detail,
        lines=(), used={}, harness_sha256="h", image="i", environment=None, repeats=2,
    )
    digest = hashlib.sha256(SHOWN.encode()).hexdigest()
    return {"files": {"shown.py": digest}, "results": {"pt_1": recorded_result(observation)}}


def case_with(folder: Path, before: Result, after: Result) -> Path:
    (folder / "evidence").mkdir()
    (folder / "shown.py").write_text(SHOWN)
    document = {"tier": "tests", "probes": [{"id": "pt_1", "target": TARGET}], "sides": {"before": side(before), "after": side(after)}}
    (folder / "evidence" / "probes.json").write_text(json.dumps(document))
    return folder


@pytest.mark.parametrize(("before", "after"), [(NOT_FALSE, PASSED), (WRONG_TYPE, NOT_TRUE), (NOT_FALSE, NOT_TRUE)])
def test_a_test_that_passes_or_fails_another_way_after_the_change_is_evidence(tmp_path, before, after):
    run(case_with(tmp_path, before, after))


@pytest.mark.parametrize("both", [PASSED, NOT_TRUE])
def test_a_test_with_one_result_on_both_sides_is_refused(tmp_path, both):
    with pytest.raises(AssertionError, match="gave the same result on both sides"):
        run(case_with(tmp_path, both, both))
