"""The sandbox adapters: the local twin runs the harness as the container does, repeats are compared, and recorded
results replay with no Docker."""

import pytest

from curator.adapters.sandbox import DockerSandbox, LocalSandbox, RecordedSandbox, harness_sha256
from curator.adapters.store import FileStore
from curator.domain.contracts import Probe
from curator.services.ports import ProbeRun, ReplayMiss
from tests.evidence_support import built_image, docker_sandbox


ALLOW = ("urllib.parse",)
SOURCE = b"from urllib.parse import urlparse\n\n\ndef port(url):\n    return urlparse(url).port\n"


def probe(identifier: str, url: str) -> Probe:
    return Probe(id=identifier, tier="harness", target="pkg/mod.py::port", args=(url,), self_attrs={}, read="return", asserted=None, origin="generated", origin_ref=None, overlay=None)


RUN = ProbeRun(revision="a" * 40, files={"pkg/mod.py": SOURCE}, probes=(probe("p1", "https://x.org:8443/"), probe("p2", "https://x.org/")))


def test_the_local_sandbox_observes_each_probe_twice_and_agrees(codecourt):
    first, second = LocalSandbox(harness=codecourt.harness(), stdlib_allow=ALLOW, repeats=2).observe(RUN)
    assert (first.probe_id, first.outcome, first.value, first.repeats) == ("p1", "value", 8443, 2)
    assert second.value is None and second.lines == (5,)
    assert first.used == {"pkg/mod.py": ((1, 1), (4, 5))}
    assert first.harness_sha256 == harness_sha256(codecourt.harness()) and first.revision == RUN.revision


def test_a_missing_file_gives_absent(codecourt):
    run = ProbeRun(revision="b" * 40, files={}, probes=(probe("p1", "x"),))
    (observation,) = LocalSandbox(harness=codecourt.harness(), stdlib_allow=ALLOW, repeats=1).observe(run)
    assert observation.outcome == "absent"


def test_recorded_results_replay_without_the_inner_sandbox(tmp_path, codecourt):
    store = FileStore(tmp_path)
    recording = RecordedSandbox(inner=LocalSandbox(harness=codecourt.harness(), stdlib_allow=ALLOW, repeats=1), store=store, run_id="r1", harness=harness_sha256(codecourt.harness()))
    recorded = recording.observe(RUN)
    replay = RecordedSandbox(inner=None, store=FileStore(tmp_path), run_id="r2", harness=harness_sha256(codecourt.harness()))
    assert replay.observe(RUN) == recorded
    changed = ProbeRun(revision=RUN.revision, files={"pkg/mod.py": SOURCE + b"\n"}, probes=RUN.probes)
    with pytest.raises(ReplayMiss):
        replay.observe(changed)


def test_the_docker_command_has_no_network_a_read_only_root_and_no_privileges():
    sandbox = DockerSandbox(image="sha256:abc", memory="1g", cpus="1", batch_seconds=120, repeats=2, stdlib_allow=ALLOW, pids_limit=64)
    command = sandbox.command("/tmp/batch", "curator-probe-1")
    for flag in ("--rm", "--read-only", "--network", "none", "--user", "nobody", "--cap-drop", "ALL", "no-new-privileges", "--pids-limit", "--memory", "1g", "--cpus"):
        assert flag in command
    assert "/tmp/batch:/work:ro" in command and command[-1] == "sha256:abc"


@pytest.mark.live
def test_the_docker_sandbox_gives_the_same_observations_as_the_local_twin(policy, codecourt):
    docker = docker_sandbox(policy.sandbox, built_image(codecourt.root)).observe(RUN)
    local = LocalSandbox(harness=codecourt.harness(), stdlib_allow=ALLOW, repeats=2).observe(RUN)
    assert [(item.outcome, item.value, item.lines, item.used, item.repeats) for item in docker] == [(item.outcome, item.value, item.lines, item.used, item.repeats) for item in local]
