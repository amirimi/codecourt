"""The second tier's adapter without Docker: agreement across runs, the overlay, the stand-in metadata, and replay."""

from datetime import date
from pathlib import Path

import pytest

from curator.adapters.store import FileStore
from curator.adapters.tests_sandbox import RecordedTestRunner, SuiteReport, SuiteResult, lay_overlay, lay_version_files, observations_of, stand_in_metadata
from curator.domain.contracts import Probe, ProbeOverlay
from curator.domain.dependencies import EnvironmentLock, EnvironmentSpec
from curator.services.ports import ReplayMiss, SuiteRun


NODE = "tests/test_x.py::test_y"
SPEC = EnvironmentSpec(id="es_1", python="3.12.16", requirements=("pytest",), exclude_newer=date(2024, 1, 1), project="pkg", source_root="", plugins=())
LOCK = EnvironmentLock(id="env_1", spec="es_1", python="3.12.16", status="resolved", pins=("pytest==8.0.0",), dropped=(), detail="")


def probe() -> Probe:
    overlay = ProbeOverlay(revision="head", paths=("tests/test_x.py",))
    return Probe(id="pt_1", tier="tests", target=NODE, args=(), self_attrs={}, read="outcome", asserted=None, origin="test_diff", origin_ref=None, overlay=overlay)


def run() -> SuiteRun:
    return SuiteRun(revision="base", overlay={"tests/test_x.py": b"def test_y():\n    assert False\n"}, probes=(probe(),), spec=SPEC, environment=LOCK)


def report(outcome: str, detail: str | None) -> SuiteReport:
    return SuiteReport(results=(SuiteResult(node=NODE, outcome=outcome, exception="AssertionError", detail=detail, used={"pkg/mod.py": ((3, 4),)}),))


def test_repeats_count_the_runs_that_agree_with_the_first():
    agreed = observations_of([report("failed", "assert False"), report("failed", "assert False")], run(), "image", "runner")
    split = observations_of([report("failed", "assert False"), report("failed", "assert 0")], run(), "image", "runner")
    assert (agreed[0].outcome, agreed[0].repeats, agreed[0].environment) == ("failed", 2, "env_1")
    assert split[0].repeats == 1


def test_the_overlay_writes_and_deletes_inside_the_tree_and_refuses_to_leave_it(tmp_path: Path):
    tree = tmp_path / "tree"
    (tree / "tests").mkdir(parents=True)
    (tree / "tests" / "old.py").write_text("x = 1\n")
    lay_overlay(tree, {"tests/new.py": b"y = 2\n", "tests/old.py": None})
    assert (tree / "tests" / "new.py").read_text() == "y = 2\n"
    assert not (tree / "tests" / "old.py").exists()
    with pytest.raises(AssertionError):
        lay_overlay(tree, {"../escape.py": b""})


def test_the_stand_in_metadata_names_the_project(tmp_path: Path):
    stand_in_metadata(tmp_path, "my-pkg", ())
    assert (tmp_path / "my_pkg-0.0.0.dist-info" / "METADATA").read_text().splitlines()[1] == "Name: my-pkg"


def test_replay_refuses_a_run_it_never_recorded(tmp_path: Path):
    runner = RecordedTestRunner(inner=None, store=FileStore(tmp_path / "store"), run_id="replay", runner="runner", image="image")
    with pytest.raises(ReplayMiss):
        runner.run(run())


def test_the_stand_in_metadata_registers_the_project_s_pytest_plugins(tmp_path: Path):
    stand_in_metadata(tmp_path, "anyio", ("anyio = anyio.pytest_plugin",))
    assert (tmp_path / "anyio-0.0.0.dist-info" / "entry_points.txt").read_text() == "[pytest11]\nanyio = anyio.pytest_plugin\n"


def test_the_stand_in_metadata_writes_no_entry_points_without_plugins(tmp_path: Path):
    stand_in_metadata(tmp_path, "my-pkg", ())
    assert not (tmp_path / "my_pkg-0.0.0.dist-info" / "entry_points.txt").exists()


URLLIB3_PYPROJECT = """
[project]
name = "urllib3"

[tool.hatch.build.hooks.vcs]
version-file = "src/urllib3/_version.py"
"""


def test_a_version_file_the_build_would_generate_gets_a_stand_in(tmp_path: Path):
    (tmp_path / "src" / "urllib3").mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text(URLLIB3_PYPROJECT)
    lay_version_files(tmp_path)
    assert (tmp_path / "src" / "urllib3" / "_version.py").read_text() == 'version = __version__ = "0.0.0"\nversion_tuple = __version_tuple__ = (0, 0, 0)\n'


def test_a_version_file_the_tree_holds_is_left_alone(tmp_path: Path):
    (tmp_path / "src" / "urllib3").mkdir(parents=True)
    (tmp_path / "src" / "urllib3" / "_version.py").write_text('__version__ = "2.0.0"\n')
    (tmp_path / "pyproject.toml").write_text(URLLIB3_PYPROJECT)
    lay_version_files(tmp_path)
    assert (tmp_path / "src" / "urllib3" / "_version.py").read_text() == '__version__ = "2.0.0"\n'
