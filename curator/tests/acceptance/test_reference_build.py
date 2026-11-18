"""M2's done-when, offline: the reference episode built from seed psf/requests#4851 through every stage, answered from
the frozen golden store alone, renders two cases into a copy of the fixtures without the hand-written redirect cases,
and LiCode's own loader and each case's evidence check accept them."""

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from curator.adapters.store import FileStore
from curator.cli import APP_PYTHON, REPOSITORY_ROOT, replay_build
from curator.services.build import BuildReport
from tests.conftest import GOLDEN


FROZEN = GOLDEN / "reference-build"
HAND_WRITTEN = ("redirect-auth-root-uri", "redirect-auth-default-ports")
FIXTURES = REPOSITORY_ROOT / "app" / "fixtures"


def fixtures_without_redirect_cases(root: Path) -> Path:
    tree = root / "fixtures"
    shutil.copytree(FIXTURES, tree)
    for key in HAND_WRITTEN:
        shutil.rmtree(tree / "cases" / key)
    track = tree / "journeys" / "requests-credentials.yaml"
    document = yaml.safe_load(track.read_text())
    document["cases"] = [key for key in document["cases"] if key not in HAND_WRITTEN]
    track.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=120))
    return tree


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> tuple[BuildReport, Path]:
    root = tmp_path_factory.mktemp("reference")
    store = FileStore(root / "store")
    shutil.copytree(FROZEN, store.root)
    tree = fixtures_without_redirect_cases(root)
    return replay_build(store, "psf-requests", 4851, tree), tree


def new_cases(tree: Path) -> list[str]:
    return sorted(path.parent.parent.name for path in (tree / "cases").glob("*/evidence/bundle.json"))


def test_both_journeys_pass_every_gate_and_are_written(built):
    report, _ = built
    assert report.passed, [journey.stopped for journey in report.journeys]
    assert [journey.family for journey in report.journeys] == ["F1", "F2"]
    assert all(all(gate.passed for gate in journey.gates) for journey in report.journeys)
    assert report.written == "requests-credentials"


def test_the_cuts_are_the_reference_cuts(built):
    report, _ = built
    first, second = (journey.cut.code for journey in report.journeys)
    assert (first.reviewed[:8], first.base[:8], first.teaching_base[:8]) == ("857e9b7a", "dd754d13", "dd754d13")
    assert (second.reviewed[:8], second.base[:8], second.teaching_base[:8]) == ("ea9436a5", "7c812e91", "857e9b7a")


def test_the_pair_follows_the_existing_cases_in_its_track(built):
    _, tree = built
    document = yaml.safe_load((tree / "journeys" / "requests-credentials.yaml").read_text())
    assert len(new_cases(tree)) == 2
    assert document["cases"][-2:] == new_cases(tree)


def test_licode_loads_the_fixtures_with_the_new_cases(built):
    _, tree = built
    finished = subprocess.run([str(APP_PYTHON), "-m", "app.check_fixtures", "--root", str(tree)], cwd=REPOSITORY_ROOT, capture_output=True, text=True, check=False)
    assert finished.returncode == 0, finished.stderr
    assert "14 cases in 7 journeys" in finished.stdout


def test_each_new_case_runs_its_own_evidence_check(built):
    _, tree = built
    for key in new_cases(tree):
        script = f"import importlib.util, pathlib; case = pathlib.Path({str(tree / 'cases' / key)!r}); spec = importlib.util.spec_from_file_location('check', case / 'evidence' / 'check.py'); module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); module.run(case)"
        finished = subprocess.run([str(APP_PYTHON), "-c", script], cwd=REPOSITORY_ROOT, capture_output=True, text=True, check=False)
        assert finished.returncode == 0, finished.stderr


def test_with_the_cases_present_k1_drops_both_and_nothing_is_rewritten(built, tmp_path):
    _, tree = built
    before = {path: path.read_bytes() for path in tree.rglob("*") if path.is_file()}
    store = FileStore(tmp_path / "store")
    shutil.copytree(FROZEN, store.root)
    again = replay_build(store, "psf-requests", 4851, tree)
    after = {path: path.read_bytes() for path in tree.rglob("*") if path.is_file()}
    assert not again.passed
    assert {journey.stopped.reason for journey in again.journeys if journey.stopped is not None} >= {"K1"}
    assert before == after
