"""The second tier in Docker: a test that tries to reach the network from inside a run is refused. Live, because it
resolves and installs pytest from PyPI and runs the tier-2 image."""

from datetime import date
from pathlib import Path

import pytest

from curator.adapters.tests_sandbox import DockerEnvironments, DockerTestRunner, runner_sha256
from curator.domain.contracts import Probe, ProbeOverlay
from curator.domain.dependencies import EnvironmentSpec
from curator.services.ports import SuiteRun


NODE = "tests/test_network.py::test_reaches_the_network"
TEST = b"""import socket


def test_reaches_the_network():
    socket.create_connection(("1.1.1.1", 53), timeout=5).close()
"""


class OneFileTree:
    def export(self, revision: str, directory: Path) -> None:
        (directory / "tests").mkdir()


@pytest.mark.live
def test_a_test_run_has_no_network(tmp_path, policy):
    environments = DockerEnvironments(image=policy.tests_sandbox.image, home=tmp_path / "home", cache_bytes=policy.tests_sandbox.cache_bytes)
    spec = EnvironmentSpec(id="es_network", python="3.12.16", requirements=("pytest",), exclude_newer=date(2025, 1, 1), project=None, source_root="", plugins=())
    lock = environments.resolve(spec)
    assert lock.status == "resolved"
    runner = DockerTestRunner(policy=policy.tests_sandbox, environments=environments, trees=OneFileTree(), runner=runner_sha256())
    overlay = ProbeOverlay(revision="head", paths=("tests/test_network.py",))
    probe = Probe(id="pt_network", tier="tests", target=NODE, args=(), self_attrs={}, read="outcome", asserted=None, origin="test_diff", origin_ref=None, overlay=overlay)
    found = runner.run(SuiteRun(revision="head", overlay={"tests/test_network.py": TEST}, probes=(probe,), spec=spec, environment=lock))
    assert (found[0].outcome, found[0].repeats) == ("failed", 2)
    assert found[0].exception in ("OSError", "ConnectionRefusedError", "TimeoutError", "gaierror")
