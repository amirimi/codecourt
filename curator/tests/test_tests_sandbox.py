"""The second tier's adapter without Docker: agreement across runs, the overlay, the stand-in metadata, and replay."""

import hashlib
import json
import os
import subprocess
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

import pytest

from curator.adapters import tests_sandbox
from curator.adapters.store import FileStore
from curator.adapters.tests_sandbox import NOT_INSTALLED, READY, DockerEnvironments, DockerTestRunner, RecordedTestRunner, SuiteReport, SuiteResult, environment_bytes, lay_overlay, lay_version_files, docker_is_rootless, folder_owner, observations_of, python_run_key, spec_key, stand_in_metadata
from curator.domain.contracts import Observation, Probe, ProbeOverlay
from curator.domain.dependencies import EnvironmentLock, EnvironmentSpec, SourceBuild, builds_by
from curator.domain.policy import Policy
from curator.services.ports import PythonSetting, ReplayMiss, SuiteRun


NODE = "tests/test_x.py::test_y"
SPEC = EnvironmentSpec(id="es_1", python="3.12.16", requirements=("pytest",), exclude_newer=date(2024, 1, 1), project="pkg", source_root="", plugins=())
LOCK = EnvironmentLock(id="env_1", spec="es_1", python="3.12.16", status="resolved", pins=("pytest==8.0.0",), dropped=(), detail="")


def probe() -> Probe:
    overlay = ProbeOverlay(revision="head", paths=("tests/test_x.py",))
    return Probe(id="pt_1", tier="tests", target=NODE, args=(), self_attrs={}, read="outcome", asserted=None, origin="test_diff", origin_ref=None, overlay=overlay)


def run() -> SuiteRun:
    return SuiteRun(revision="base", overlay={"tests/test_x.py": b"def test_y():\n    assert False\n"}, probes=(probe(),), setting=PythonSetting(spec=SPEC, environment=LOCK))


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
    stand_in_metadata(tmp_path, "my-pkg", "0.0.0", ())
    assert (tmp_path / "my_pkg-0.0.0.dist-info" / "METADATA").read_text().splitlines()[1] == "Name: my-pkg"


def test_replay_refuses_a_run_it_never_recorded(tmp_path: Path):
    runner = RecordedTestRunner(inner=None, store=FileStore(tmp_path / "store"), run_id="replay", runner="runner", image="image", key_of=python_run_key)
    with pytest.raises(ReplayMiss):
        runner.run(run())


def test_the_stand_in_metadata_registers_the_project_s_pytest_plugins(tmp_path: Path):
    stand_in_metadata(tmp_path, "anyio", "0.0.0", ("anyio = anyio.pytest_plugin",))
    assert (tmp_path / "anyio-0.0.0.dist-info" / "entry_points.txt").read_text() == "[pytest11]\nanyio = anyio.pytest_plugin\n"


def test_the_stand_in_metadata_writes_no_entry_points_without_plugins(tmp_path: Path):
    stand_in_metadata(tmp_path, "my-pkg", "0.0.0", ())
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
    lay_version_files(tmp_path, "0.0.0")
    assert (tmp_path / "src" / "urllib3" / "_version.py").read_text() == 'version = __version__ = "0.0.0"\nversion_tuple = __version_tuple__ = (0, 0, 0)\n'


def test_a_version_file_the_tree_holds_is_left_alone(tmp_path: Path):
    (tmp_path / "src" / "urllib3").mkdir(parents=True)
    (tmp_path / "src" / "urllib3" / "_version.py").write_text('__version__ = "2.0.0"\n')
    (tmp_path / "pyproject.toml").write_text(URLLIB3_PYPROJECT)
    lay_version_files(tmp_path, "0.0.0")
    assert (tmp_path / "src" / "urllib3" / "_version.py").read_text() == '__version__ = "2.0.0"\n'


PYTEST_PYPROJECT = """
[tool.setuptools_scm]
write_to = "src/_pytest/_version.py"

[tool.pytest.ini_options]
addopts = "-rfEX -p pytester"
"""


class PytestTree:
    def export(self, revision: str, directory: Path) -> None:
        (directory / "src" / "_pytest").mkdir(parents=True)
        (directory / "pyproject.toml").write_text(PYTEST_PYPROJECT)


def prepared(tmp_path: Path, policy: Policy, pins: tuple[str, ...]) -> Path:
    environments = DockerEnvironments(image="image", home=tmp_path / "home", cache_bytes=1, source_builds=())
    runner = DockerTestRunner(policy=policy.tests_sandbox, environments=environments, trees=PytestTree(), runner="runner")
    spec = SPEC.model_copy(update={"project": "pytest"})
    lock = LOCK.model_copy(update={"pins": pins})
    work = tmp_path / "work"
    work.mkdir()
    runner.prepare(SuiteRun(revision="base", overlay={}, probes=(probe(),), setting=PythonSetting(spec=spec, environment=lock)), work)
    return work


def test_a_project_pinned_in_its_own_environment_stands_in_at_that_version(tmp_path: Path, policy: Policy):
    work = prepared(tmp_path, policy, ("pluggy==1.4.0", "pytest==8.0.0"))
    assert (work / "tree" / "src" / "_pytest" / "_version.py").read_text() == 'version = __version__ = "8.0.0"\nversion_tuple = __version_tuple__ = (8, 0, 0)\n'
    assert (work / "meta" / "pytest-8.0.0.dist-info" / "METADATA").read_text().splitlines()[2] == "Version: 8.0.0"


def test_a_run_asks_for_the_plugins_the_revision_s_own_options_name(tmp_path: Path, policy: Policy):
    work = prepared(tmp_path, policy, ("pytest==8.0.0",))
    assert json.loads((work / "request.json").read_text())["plugins"] == ["pytester"]


def test_a_recorded_resolution_answers_only_for_the_source_builds_it_was_made_with():
    old = hashlib.sha256(json.dumps(["resolve", SPEC.model_dump(mode="json"), "image"], sort_keys=True).encode()).hexdigest()
    assert spec_key(SPEC, "image", ()) == old
    assert spec_key(SPEC, "image", ("forbiddenfruit==0.1.4",)) != old


def test_an_environment_s_size_is_measured_once_and_keeps_its_last_use(tmp_path):
    (tmp_path / "module.py").write_text("x = 1\n")
    (tmp_path / READY).touch()
    os.utime(tmp_path / READY, (1000, 1000))
    assert environment_bytes(tmp_path) == 6
    assert (tmp_path / READY).stat().st_mtime == 1000
    (tmp_path / "module.py").write_text("x = 1\ny = 2\n")
    assert environment_bytes(tmp_path) == 6


@dataclass
class Counted:
    """Passes every test and counts the batches it ran."""

    batches: int = 0

    def run(self, run: SuiteRun) -> tuple[Observation, ...]:
        self.batches += 1
        return observations_of([report("passed", None)], run, "image", "runner")


def test_two_commits_with_the_same_edited_test_each_get_their_own_probes_back(tmp_path: Path):
    inner = Counted()
    runner = RecordedTestRunner(inner=inner, store=FileStore(tmp_path / "store"), run_id="scan", runner="runner", image="image", key_of=python_run_key)
    other = replace(run(), probes=(probe().model_copy(update={"id": "pt_2"}),))
    for _ in range(2):
        assert [item.probe_id for item in runner.run(run())] == ["pt_1"]
        assert [item.probe_id for item in runner.run(other)] == ["pt_2"]
    assert inner.batches == 2


def test_runs_whose_failure_differs_only_in_an_object_s_address_agree():
    found = observations_of([report("failed", "assert <Tag @ 125413354832576> in []"), report("failed", "assert <Tag @ 133215858125888> in []")], run(), "image", "runner")
    assert (found[0].repeats, found[0].detail) == (2, "assert <Tag @ N> in []")


def test_a_dated_source_build_applies_from_its_release_day():
    builds = (SourceBuild(pin="forbiddenfruit==0.1.4"), SourceBuild(pin="flasgger==0.9.7.1", released=date(2023, 5, 18)))
    assert builds_by(date(2023, 5, 17), builds) == ("forbiddenfruit==0.1.4",)
    assert builds_by(date(2023, 5, 18), builds) == ("forbiddenfruit==0.1.4", "flasgger==0.9.7.1")


def test_a_source_build_names_one_exact_version():
    with pytest.raises(ValueError):
        SourceBuild(pin="flasgger>=0.9")


def test_every_install_joins_one_lasting_network(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    commands: list[list[str]] = []

    def kept(command: list[str], seconds: int) -> bytes:
        commands.append(command)
        return b""

    monkeypatch.setattr(tests_sandbox, "docker_output", kept)
    monkeypatch.setattr(tests_sandbox, "network_holder", lambda image: "holder")
    environments = DockerEnvironments(image="image", home=tmp_path, cache_bytes=1, source_builds=())
    environments.resolve(SPEC)
    environments.installed(LOCK)
    assert [command[command.index("--network") + 1] for command in commands] == ["container:holder", "container:holder"]


@dataclass
class Offline:
    """Cannot install the environment on the first run, and passes on the next."""

    batches: int = 0

    def run(self, run: SuiteRun) -> tuple[Observation, ...]:
        self.batches += 1
        if self.batches == 1:
            return observations_of([report("harness_error", f"{NOT_INSTALLED}: Failed to download")], run, "image", "runner")
        return observations_of([report("passed", None)], run, "image", "runner")


def test_a_run_whose_environment_did_not_install_is_asked_again(tmp_path: Path):
    inner = Offline()
    runner = RecordedTestRunner(inner=inner, store=FileStore(tmp_path / "store"), run_id="scan", runner="runner", image="image", key_of=python_run_key)
    assert [runner.run(run())[0].outcome for _ in range(3)] == ["harness_error", "passed", "passed"]
    assert inner.batches == 2


@pytest.mark.parametrize(("options", "owner"), [('["name=seccomp,profile=builtin","name=rootless"]', "0:0"), ('["name=seccomp,profile=builtin"]', f"{os.getuid()}:{os.getgid()}")])
def test_a_container_that_writes_to_the_store_runs_as_whoever_owns_it(monkeypatch, options, owner):
    def answered(command: list[str], capture_output: bool, text: bool, check: bool) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 0, options, "")

    docker_is_rootless.cache_clear()
    monkeypatch.setattr(subprocess, "run", answered)
    assert folder_owner() == owner
    docker_is_rootless.cache_clear()
