"""Each Requests case's evidence script, and each curated case's, runs the case's own excerpt and checks the behaviour its explanation states."""

import importlib.util
from pathlib import Path

import pytest

from app.practice import FIXTURES
from tests.support.catalogue import curated_cases


CASE_FOLDERS = FIXTURES / "cases"
CASES = ["netrc-hostname-lookup", "redirect-auth-root-uri", "redirect-auth-default-ports", "shared-ssl-context"]


def evidence(case: str):
    path = CASE_FOLDERS / case / "evidence" / "check.py"
    spec = importlib.util.spec_from_file_location(f"evidence_{case.replace('-', '_')}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("case", [*CASES, *sorted(curated_cases())])
def test_the_case_behaves_as_its_explanation_says(case):
    evidence(case).run(CASE_FOLDERS / case)


def test_every_case_with_a_behaviour_to_check_has_an_evidence_script():
    with_scripts = {path.parent.parent.name for path in CASE_FOLDERS.glob("*/evidence/check.py")}
    assert with_scripts == set(CASES) | curated_cases()
