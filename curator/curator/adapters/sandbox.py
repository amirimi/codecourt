"""The sandbox zone: probes run by the evidence harness in a disposable container, its local twin for offline tests,
and a recording wrapper whose results replay from the store with no Docker.

Each batch is a directory holding the files, `probes.json` and `batch.json`, mounted read-only. The harness's
output is validated against `HarnessReport` before anything reads it. A batch runs `repeats` times in fresh
processes, and an observation's `repeats` counts the runs that agree with the first, so a value that differs between
two runs records fewer repeats than were made."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from pydantic import JsonValue, ValidationError

from curator.domain.contracts import Frozen, Observation, ObservationOutcome, Probe, short_id
from curator.domain.policy import SandboxPolicy
from curator.services.ports import ProbeRun, ReplayMiss, Sandbox, Store


WORK = "/work"
LOCAL_IMAGE = "local"
UNKNOWN_HARNESS = "unknown"
STARTUP_SECONDS = 30


class HarnessResult(Frozen):
    probe_id: str
    outcome: ObservationOutcome
    value: JsonValue
    exception: str | None
    lines: tuple[int, ...]
    used: dict[str, tuple[tuple[int, int], ...]]
    detail: str | None


class HarnessReport(Frozen):
    harness_sha256: str
    results: tuple[HarnessResult, ...]


def harness_sha256(harness: Path) -> str:
    return hashlib.sha256(harness.read_bytes()).hexdigest()


def probe_request(probes: tuple[Probe, ...], stdlib_allow: tuple[str, ...]) -> str:
    entries = [{"id": probe.id, "target": probe.target, "args": list(probe.args), "self_attrs": probe.self_attrs, "read": probe.read} for probe in probes]
    return json.dumps({"stdlib_allow": list(stdlib_allow), "probes": entries}, sort_keys=True)


def write_batch(run: ProbeRun, stdlib_allow: tuple[str, ...], directory: Path) -> dict[str, str]:
    """Writes the batch world-readable, because the container runs as `nobody`, and returns the file mapping."""
    files = directory / "files"
    files.mkdir()
    mapping: dict[str, str] = {}
    for index, (upstream, data) in enumerate(sorted(run.files.items())):
        local = files / f"{index}.py"
        local.write_bytes(data)
        local.chmod(0o444)
        mapping[upstream] = f"files/{index}.py"
    (directory / "probes.json").write_text(probe_request(run.probes, stdlib_allow))
    (directory / "batch.json").write_text(json.dumps({"files": mapping}, sort_keys=True))
    for path in (directory / "probes.json", directory / "batch.json"):
        path.chmod(0o444)
    files.chmod(0o555)
    directory.chmod(0o555)
    return mapping


def parse_report(output: bytes, run: ProbeRun) -> HarnessReport | None:
    """The harness's output when it is valid and answers exactly the probes asked, else None."""
    try:
        report = HarnessReport.model_validate_json(output)
    except ValidationError:
        return None
    if tuple(result.probe_id for result in report.results) != tuple(probe.id for probe in run.probes):
        return None
    return report


def failed_report(run: ProbeRun, outcome: ObservationOutcome, harness: str, detail: str) -> HarnessReport:
    results = tuple(
        HarnessResult(probe_id=probe.id, outcome=outcome, value=None, exception=None, lines=(), used={}, detail=detail)
        for probe in run.probes
    )
    return HarnessReport(harness_sha256=harness, results=results)


def same_result(left: HarnessResult, right: HarnessResult) -> bool:
    return (left.outcome, left.value, left.exception, left.lines, left.used) == (right.outcome, right.value, right.exception, right.lines, right.used)


def observations(reports: list[HarnessReport], run: ProbeRun, image: str) -> tuple[Observation, ...]:
    assert reports, "a batch runs at least once"
    first = reports[0]
    found = []
    for index, result in enumerate(first.results):
        agreeing = sum(1 for report in reports if same_result(report.results[index], result))
        found.append(
            Observation(
                id=short_id("ob", result.probe_id, run.revision, first.harness_sha256),
                probe_id=result.probe_id,
                revision=run.revision,
                outcome=result.outcome,
                value=result.value,
                exception=result.exception,
                detail=None,
                lines=result.lines,
                used=result.used,
                harness_sha256=first.harness_sha256,
                image=image,
                environment=None,
                repeats=agreeing,
            )
        )
    return tuple(found)


def run_command(command: list[str], seconds: int, run: ProbeRun, harness: str) -> HarnessReport:
    try:
        finished = subprocess.run(command, capture_output=True, timeout=seconds, check=False)
    except subprocess.TimeoutExpired:
        return failed_report(run, "timeout", harness, f"the batch ran past {seconds} seconds")
    report = parse_report(finished.stdout, run)
    if report is None:
        detail = finished.stderr.decode(errors="replace").strip()[-500:]
        return failed_report(run, "harness_error", harness, f"the harness gave no valid report: {detail}")
    return report


@dataclass(frozen=True)
class DockerSandbox:
    """Each run is a new container with no network, a read-only root and mount, no capabilities and a non-root user."""

    image: str
    memory: str
    cpus: str
    batch_seconds: int
    repeats: int
    stdlib_allow: tuple[str, ...]
    pids_limit: int

    @staticmethod
    def from_policy(policy: SandboxPolicy, stdlib_allow: tuple[str, ...]) -> DockerSandbox:
        return DockerSandbox(
            image=policy.image,
            memory=policy.memory,
            cpus=policy.cpus,
            batch_seconds=policy.batch_seconds,
            repeats=policy.repeats,
            stdlib_allow=stdlib_allow,
            pids_limit=64,
        )

    def command(self, directory: str, name: str) -> list[str]:
        return [
            "docker", "run", "--rm", "--name", name,
            "--network", "none",
            "--read-only",
            "--user", "nobody",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--pids-limit", str(self.pids_limit),
            "--memory", self.memory,
            "--cpus", self.cpus,
            "--volume", f"{directory}:{WORK}:ro",
            self.image,
        ]

    def run_once(self, run: ProbeRun) -> HarnessReport:
        name = f"curator-probe-{uuid.uuid4().hex[:12]}"
        with tempfile.TemporaryDirectory(prefix="curator-batch-") as temporary:
            batch = Path(temporary) / "batch"
            batch.mkdir()
            write_batch(run, self.stdlib_allow, batch)
            report = run_command(self.command(str(batch), name), self.batch_seconds + STARTUP_SECONDS, run, UNKNOWN_HARNESS)
            subprocess.run(["docker", "rm", "--force", name], capture_output=True, check=False)
            batch.chmod(0o755)
        return report

    def observe(self, run: ProbeRun) -> tuple[Observation, ...]:
        return observations([self.run_once(run) for _ in range(self.repeats)], run, self.image)


@dataclass(frozen=True)
class LocalSandbox:
    """The harness as a `python -I` subprocess of this interpreter, with the same output. Offline tests only: it
    gives upstream code the host's filesystem and network, which the container does not."""

    harness: Path
    stdlib_allow: tuple[str, ...]
    repeats: int

    def run_once(self, run: ProbeRun) -> HarnessReport:
        with tempfile.TemporaryDirectory(prefix="curator-batch-") as temporary:
            batch = Path(temporary) / "batch"
            batch.mkdir()
            mapping = write_batch(run, self.stdlib_allow, batch)
            pairs = [f"{upstream}={local}" for upstream, local in sorted(mapping.items())]
            command = [sys.executable, "-I", "-B", str(self.harness), str(batch / "probes.json"), str(batch), *pairs]
            report = run_command(command, 120, run, harness_sha256(self.harness))
            batch.chmod(0o755)
        return report

    def observe(self, run: ProbeRun) -> tuple[Observation, ...]:
        return observations([self.run_once(run) for _ in range(self.repeats)], run, LOCAL_IMAGE)


def batch_key(run: ProbeRun, harness: str) -> str:
    files = sorted((path, hashlib.sha256(data).hexdigest()) for path, data in run.files.items())
    material = json.dumps(["observe", sorted(probe.id for probe in run.probes), run.revision, files, harness])
    return hashlib.sha256(material.encode()).hexdigest()


@dataclass(frozen=True)
class RecordedSandbox:
    """Answers a batch from the store's jobs when its key was recorded, else asks the inner sandbox and records the
    answer. With no inner sandbox it is pure replay and refuses a batch it never saw."""

    inner: Sandbox | None
    store: Store
    run_id: str
    harness: str

    def observe(self, run: ProbeRun) -> tuple[Observation, ...]:
        key = batch_key(run, self.harness)
        stored = self.store.find_job(key)
        if stored is not None:
            return tuple(Observation.model_validate(item) for item in json.loads(stored))
        if self.inner is None:
            raise ReplayMiss(f"no recorded sandbox batch for {run.revision} and {len(run.probes)} probes")
        found = self.inner.observe(run)
        self.store.commit_job(self.run_id, key, json.dumps([item.model_dump(mode="json") for item in found], sort_keys=True))
        return found
