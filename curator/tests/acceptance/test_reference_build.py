"""The reference build, offline: `should_strip_auth`'s table gives pull request 4718 a consequence in pull request 4851,
and the build of that change, answered from the frozen golden store alone, renders one case into a copy of the
fixtures without the hand-written redirect cases. LiCode's own loader and the case's evidence check accept it."""

import hashlib
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest
import yaml

from curator.adapters.licode_case import LicodeCase
from curator.adapters.licode_contract import Checkout
from curator.adapters.store import FileStore
from curator.cli import FunctionReport, build_function, policy_and_profile, replay_adapters
from tests.conftest import GOLDEN


FROZEN = GOLDEN / "reference-build"
DIGESTS = GOLDEN / "reference-build-digests.json"
HAND_WRITTEN = ("redirect-auth-root-uri", "redirect-auth-default-ports")
FUNCTION = "src/requests/sessions.py::SessionRedirectMixin.should_strip_auth"


@dataclass(frozen=True)
class Built:
    report: FunctionReport
    tree: Path
    target: LicodeCase


def fixtures_without_redirect_cases(licode: Checkout, root: Path) -> Path:
    tree = root / "fixtures"
    shutil.copytree(licode.fixtures(), tree)
    for key in HAND_WRITTEN:
        shutil.rmtree(tree / "cases" / key)
    track = tree / "journeys" / "requests-credentials.yaml"
    document = yaml.safe_load(track.read_text())
    document["cases"] = [key for key in document["cases"] if key not in HAND_WRITTEN]
    track.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=120))
    return tree


def replayed(store: FileStore, tree: Path, target: LicodeCase) -> FunctionReport:
    _, profile = policy_and_profile("psf-requests")
    return build_function(replay_adapters(store, profile, target), "psf-requests", FUNCTION, tree, 3.0)


@pytest.fixture(scope="module")
def built(tmp_path_factory, licode, licode_python) -> Built:
    root = tmp_path_factory.mktemp("reference")
    store = FileStore(root / "store")
    shutil.copytree(FROZEN, store.root)
    tree = fixtures_without_redirect_cases(licode, root)
    _, profile = policy_and_profile("psf-requests")
    target = LicodeCase(profile=profile, checkout=licode, python=licode_python)
    return Built(report=replayed(store, tree, target), tree=tree, target=target)


def new_cases(licode: Checkout, tree: Path) -> list[str]:
    """The cases the build wrote: those in the tree that the checkout's fixtures do not already hold."""
    existing = {path.name for path in (licode.fixtures() / "cases").iterdir()}
    return sorted(path.name for path in (tree / "cases").iterdir() if path.name not in existing)


def test_4718_is_fixed_by_4851_which_held_and_its_journey_passes_every_gate_and_is_written(built):
    report = built.report
    assert len(report.builds) == 1, report.lines
    build = report.builds[0]
    assert build.passed, [journey.stopped for journey in build.journeys]
    assert [journey.family for journey in build.journeys] == ["lineage"]
    assert all(gate.passed for gate in build.journeys[0].gates)
    assert build.written == "requests-credentials"
    assert report.lines == [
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


def test_the_case_follows_the_existing_cases_in_its_track_and_holds_a_context(built, licode):
    tree = built.tree
    document = yaml.safe_load((tree / "journeys" / "requests-credentials.yaml").read_text())
    assert len(new_cases(licode, tree)) == 1
    assert document["cases"][-1:] == new_cases(licode, tree)
    case = yaml.safe_load((tree / "cases" / new_cases(licode, tree)[0] / "case.yaml").read_text())
    assert case["context"]


def test_licode_loads_the_fixtures_with_the_new_cases(built, licode):
    tree = built.tree
    checked = built.target.check_fixtures(tree)
    assert checked.passed, checked.detail
    cases = len([path for path in (licode.fixtures() / "cases").iterdir() if path.is_dir()]) - len(HAND_WRITTEN) + len(new_cases(licode, tree))
    journeys = len(yaml.safe_load((licode.fixtures() / "journeys.yaml").read_text())["journeys"])
    assert f"{cases} cases in {journeys} journeys" in checked.detail


def test_each_new_case_runs_its_own_evidence_check(built, licode, licode_python):
    tree = built.tree
    for key in new_cases(licode, tree):
        script = f"import importlib.util, pathlib; case = pathlib.Path({str(tree / 'cases' / key)!r}); spec = importlib.util.spec_from_file_location('check', case / 'evidence' / 'check.py'); module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); module.run(case)"
        finished = subprocess.run([str(licode_python), "-c", script], cwd=licode.root, capture_output=True, text=True, check=False)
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


def test_the_reveal_ends_on_what_the_function_still_does_at_its_newest_change(built, licode):
    tree = built.tree
    case = yaml.safe_load((tree / "cases" / new_cases(licode, tree)[0] / "case.yaml").read_text())
    assert case["unwind"][-1]["aside"] == "At the newest change to the function, the same call returned False."


def without_clock_readings(bundle: dict) -> str:
    """The bundle's hash without the two values a replay reads from the clock: when each version was fetched and how
    long the sandbox took."""
    for version in bundle["versions"]:
        version.pop("fetched_at")
    bundle["usage"].pop("sandbox_seconds")
    return hashlib.sha256(json.dumps(bundle, sort_keys=True).encode()).hexdigest()


def test_the_built_case_and_its_track_are_byte_for_byte_those_main_built_before_the_case_contract(built, licode):
    expected = json.loads(DIGESTS.read_text())
    (key,) = new_cases(licode, built.tree)
    folder = built.tree / "cases" / key
    bundle = folder / "evidence" / "bundle.json"
    found = {str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(folder.rglob("*")) if path.is_file() and path != bundle and "__pycache__" not in path.parts}
    track = hashlib.sha256((built.tree / "journeys" / "requests-credentials.yaml").read_bytes()).hexdigest()
    assert (key, found, track) == (expected["key"], expected["files"], expected["track"])
    assert without_clock_readings(json.loads(bundle.read_text())) == expected["bundle_without_clock_readings"]
