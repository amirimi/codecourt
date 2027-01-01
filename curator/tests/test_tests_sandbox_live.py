"""The second tier in Docker: a test that tries to reach the network from inside a run is refused, and a file that
cannot be collected leaves the batch's other files to run. Live, because it resolves and installs pytest from PyPI and
runs the tier-2 image."""

from datetime import date
from pathlib import Path

import pytest

from curator.adapters.tests_sandbox import DockerEnvironments, DockerTestRunner, python_runner_sha256
from curator.domain.contracts import Probe, ProbeOverlay
from curator.domain.dependencies import EnvironmentLock, EnvironmentSpec, SourceBuild
from curator.domain.policy import Policy
from curator.services.ports import PythonSetting, SuiteRun


NODE = "tests/test_network.py::test_reaches_the_network"
TEST = b"""import socket


def test_reaches_the_network():
    socket.create_connection(("1.1.1.1", 53), timeout=5).close()
"""


BROKEN = b"""from os import no_such_name


def test_never_collected():
    assert no_such_name
"""
SOUND = b"""def test_runs_beside_a_broken_file():
    assert True
"""


class OneFileTree:
    def export(self, revision: str, directory: Path) -> None:
        (directory / "tests").mkdir()


def pytest_environment(tmp_path: Path, policy: Policy) -> tuple[DockerEnvironments, EnvironmentSpec, EnvironmentLock]:
    environments = DockerEnvironments(image=policy.tests_sandbox.image, home=tmp_path / "home", cache_bytes=policy.tests_sandbox.cache_bytes, source_builds=tuple(SourceBuild(pin=pin) for pin in policy.tests_sandbox.source_builds))
    spec = EnvironmentSpec(id="es_network", python="3.12.16", requirements=("pytest",), exclude_newer=date(2025, 1, 1), project=None, source_root="", plugins=())
    lock = environments.resolve(spec)
    assert lock.status == "resolved"
    return environments, spec, lock


def suite_probe(identifier: str, node: str, overlay: ProbeOverlay) -> Probe:
    return Probe(id=identifier, tier="tests", target=node, args=(), self_attrs={}, read="outcome", asserted=None, origin="test_diff", origin_ref=None, overlay=overlay)


@pytest.mark.live
def test_a_test_run_has_no_network(tmp_path, policy):
    environments, spec, lock = pytest_environment(tmp_path, policy)
    runner = DockerTestRunner(policy=policy.tests_sandbox, environments=environments, trees=OneFileTree(), runner=python_runner_sha256())
    overlay = ProbeOverlay(revision="head", paths=("tests/test_network.py",))
    probe = suite_probe("pt_network", NODE, overlay)
    found = runner.run(SuiteRun(revision="head", overlay={"tests/test_network.py": TEST}, probes=(probe,), setting=PythonSetting(spec=spec, environment=lock)))
    assert (found[0].outcome, found[0].repeats) == ("failed", 2)
    assert found[0].exception in ("OSError", "ConnectionRefusedError", "TimeoutError", "gaierror")


@pytest.mark.live
def test_a_file_that_cannot_be_collected_leaves_the_other_files_to_run(tmp_path, policy):
    environments, spec, lock = pytest_environment(tmp_path, policy)
    runner = DockerTestRunner(policy=policy.tests_sandbox, environments=environments, trees=OneFileTree(), runner=python_runner_sha256())
    overlay = ProbeOverlay(revision="head", paths=("tests/test_broken.py", "tests/test_sound.py"))
    broken = suite_probe("pt_broken", "tests/test_broken.py::test_never_collected", overlay)
    sound = suite_probe("pt_sound", "tests/test_sound.py::test_runs_beside_a_broken_file", overlay)
    found = runner.run(SuiteRun(revision="head", overlay={"tests/test_broken.py": BROKEN, "tests/test_sound.py": SOUND}, probes=(broken, sound), setting=PythonSetting(spec=spec, environment=lock)))
    outcomes = {observation.probe_id: (observation.outcome, observation.exception) for observation in found}
    assert outcomes == {"pt_broken": ("errored", "ImportError"), "pt_sound": ("passed", None)}


@pytest.mark.live
def test_only_the_source_build_the_policy_names_installs_without_a_wheel(tmp_path, policy):
    environments = DockerEnvironments(image=policy.tests_sandbox.image, home=tmp_path / "home", cache_bytes=policy.tests_sandbox.cache_bytes, source_builds=tuple(SourceBuild(pin=pin) for pin in policy.tests_sandbox.source_builds))
    requirements = ("blockbuster==1.5.24", "docopt==0.6.2", "pytest")
    spec = EnvironmentSpec(id="es_source", python="3.12.16", requirements=requirements, exclude_newer=date(2025, 6, 1), project=None, source_root="", plugins=())
    lock = environments.resolve(spec)
    assert lock.dropped == ("docopt==0.6.2",)
    assert "forbiddenfruit==0.1.4" in {pin.split(" ")[0] for pin in lock.pins}
    installed = environments.installed(lock)
    assert isinstance(installed, Path)
    assert list(installed.rglob("forbiddenfruit/__init__.py"))
