"""The reference build, offline: `should_strip_auth`'s table gives pull request 4718 a consequence in pull request 4851,
and the build of that change, answered from the frozen golden store alone, renders one case into a copy of the
fixtures without the hand-written redirect cases. CodeCourt's own loader and the case's evidence check accept it."""

import hashlib
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from curator.adapters.codecourt_case import CodeCourtCase
from curator.adapters.codecourt_contract import Checkout
from curator.adapters.store import FileStore
from curator.services.funnel import FunctionReport
from curator.commands.building import build_function
from curator.commands.wiring import policy_and_profile, published_by, recorded_time, replay_adapters
from curator.services.reference import REFERENCE, reference_tree
from tests.conftest import GOLDEN


FROZEN = GOLDEN / "reference-build"
DIGESTS = GOLDEN / "reference-build-digests.json"
WRITTEN = f"{REFERENCE.track}-2"


@dataclass(frozen=True)
class Built:
    report: FunctionReport
    tree: Path
    target: CodeCourtCase


def replayed(store: FileStore, tree: Path, target: CodeCourtCase) -> FunctionReport:
    _, profile = policy_and_profile(REFERENCE.profile)
    return build_function(replay_adapters(store, profile, target, recorded_time(store), published_by(target)), REFERENCE.profile, REFERENCE.function, tree, 3.0, "reference")


@pytest.fixture(scope="module")
def built(tmp_path_factory, codecourt, codecourt_python) -> Built:
    root = tmp_path_factory.mktemp("reference")
    store = FileStore(root / "store")
    shutil.copytree(FROZEN, store.root)
    tree = reference_tree(codecourt.fixtures(), root / "fixtures")
    _, profile = policy_and_profile(REFERENCE.profile)
    target = CodeCourtCase(profile=profile, checkout=codecourt, python=codecourt_python)
    return Built(report=replayed(store, tree, target), tree=tree, target=target)


def new_cases(codecourt: Checkout, tree: Path) -> list[str]:
    """The cases the build wrote: those in the tree that the checkout's fixtures do not already hold."""
    existing = {path.name for path in (codecourt.fixtures() / "cases").iterdir()}
    return sorted(path.name for path in (tree / "cases").iterdir() if path.name not in existing)


def test_4718_is_fixed_by_4851_which_held_and_its_journey_passes_every_gate_and_is_written(built):
    report = built.report
    assert len(report.builds) == 1, report.lines()
    build = report.builds[0]
    assert build.passed, [journey.stopped for journey in build.journeys]
    assert [journey.family for journey in build.journeys] == ["lineage"]
    assert all(gate.passed for gate in build.journeys[0].gates)
    assert build.written == WRITTEN
    assert report.lines() == [
        "857e9b7a\tfixed\tfixed by ea9436a5, ends held",
        "ea9436a5\theld\t4 rows flipped",
        "ea9436a5\theld\tno review, comment or rewritten assertion carries a judgement to test",
    ]


def test_the_cut_is_4718_as_merged_against_its_own_base(built):
    report = built.report
    journey = report.builds[0].journeys[0]
    assert journey.cut is not None and journey.cut.code is not None
    code = journey.cut.code
    assert (code.reviewed[:8], code.base[:8], code.teaching_base[:8]) == ("857e9b7a", "dd754d13", "dd754d13")


def test_the_case_opens_a_new_track_beside_the_one_on_main_and_holds_a_context(built, codecourt):
    tree = built.tree
    document = yaml.safe_load((tree / "journeys" / f"{WRITTEN}.yaml").read_text())
    assert len(new_cases(codecourt, tree)) == 1
    assert document["cases"] == new_cases(codecourt, tree)
    case = yaml.safe_load((tree / "cases" / new_cases(codecourt, tree)[0] / "case.yaml").read_text())
    assert case["context"]


def test_codecourt_loads_the_fixtures_with_the_new_cases(built, codecourt):
    tree = built.tree
    checked = built.target.check_fixtures(tree)
    assert checked.passed, checked.detail
    cases = len([path for path in (codecourt.fixtures() / "cases").iterdir() if path.is_dir()]) - len(REFERENCE.removed) + len(new_cases(codecourt, tree))
    journeys = len(yaml.safe_load((codecourt.fixtures() / "journeys.yaml").read_text())["journeys"]) + 1
    assert f"{cases} cases in {journeys} journeys" in checked.detail


def test_each_new_case_runs_its_own_evidence_check(built, codecourt, codecourt_python):
    tree = built.tree
    for key in new_cases(codecourt, tree):
        script = f"import importlib.util, pathlib; case = pathlib.Path({str(tree / 'cases' / key)!r}); spec = importlib.util.spec_from_file_location('check', case / 'evidence' / 'check.py'); module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); module.run(case)"
        finished = subprocess.run([str(codecourt_python), "-c", script], cwd=codecourt.root, capture_output=True, text=True, check=False)
        assert finished.returncode == 0, finished.stderr


def test_with_the_case_present_k1_drops_it_and_nothing_is_rewritten(built, tmp_path):
    tree = built.tree
    before = {path: path.read_bytes() for path in tree.rglob("*") if path.is_file()}
    store = FileStore(tmp_path / "store")
    shutil.copytree(FROZEN, store.root)
    again = replayed(store, tree, built.target).builds[0]
    after = {path: path.read_bytes() for path in tree.rglob("*") if path.is_file()}
    assert not again.passed
    assert {journey.stopped.reason for journey in again.journeys if journey.stopped is not None} >= {"K1"}
    assert before == after


def test_the_reveal_ends_on_what_the_function_still_does_at_its_newest_change(built, codecourt):
    tree = built.tree
    case = yaml.safe_load((tree / "cases" / new_cases(codecourt, tree)[0] / "case.yaml").read_text())
    assert case["unwind"][-1]["aside"] == "At the newest change to the function, the same call returned False."


def digests(folder: Path) -> dict[str, str]:
    return {str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(folder.rglob("*")) if path.is_file() and "__pycache__" not in path.parts}


def test_the_replayed_case_and_its_track_are_byte_for_byte_the_frozen_build(built, codecourt):
    """A replay reads its clock from the store, so every file is the same on every run and on every day."""
    expected = json.loads(DIGESTS.read_text())
    (key,) = new_cases(codecourt, built.tree)
    track = hashlib.sha256((built.tree / "journeys" / f"{WRITTEN}.yaml").read_bytes()).hexdigest()
    assert (key, digests(built.tree / "cases" / key), track) == (expected["key"], expected["files"], expected["track"])
