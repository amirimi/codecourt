"""The second sandbox tier: environments resolved and installed from wheels with network, test runs with none, and
the recording twins whose results replay from the store with no Docker.

Provisioning runs `provision.py` in the tier-2 image as the owner's user, with the uv cache and the environment
directory mounted. A test run exports the revision's tree, lays the overlay over it, adds stand-in metadata for the
project so `importlib.metadata` finds it, and runs `run_tests.py` with the environment's own interpreter in a new
container: no network, a read-only root, everything mounted read-only, a non-root user. Each batch runs `repeats`
times, and an observation's `repeats` counts the runs that agree with the first."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from pydantic import ValidationError

from curator.adapters.git_objects import full_clone
from curator.domain.contracts import Frozen, Observation, ObservationOutcome, short_id
from curator.domain.dependencies import PLUGIN_GROUP, EnvironmentLock, EnvironmentSpec, generated_version_files, lock_id
from curator.domain.policy import SuiteSandboxPolicy
from curator.services.ports import ReplayMiss, Store, SuiteRun, Trees


TIER2 = resources.files("curator").joinpath("sandbox", "tier2")
RUNNER_FILES = ("curator_trace.py", "run_tests.py")
STARTUP_SECONDS = 30
PROVISION_SECONDS = 900
READY = ".ready"


def runner_sha256() -> str:
    digest = hashlib.sha256()
    for name in RUNNER_FILES:
        digest.update((TIER2 / name).read_bytes())
    return digest.hexdigest()


class SuiteResult(Frozen):
    node: str
    outcome: ObservationOutcome
    exception: str | None
    detail: str | None
    used: dict[str, tuple[tuple[int, int], ...]]


class SuiteReport(Frozen):
    results: tuple[SuiteResult, ...]


class ResolveReport(Frozen):
    status: str
    pins: tuple[str, ...]
    dropped: tuple[str, ...]
    detail: str


class InstallReport(Frozen):
    status: str
    detail: str


def docker_output(command: list[str], seconds: int) -> bytes | None:
    try:
        finished = subprocess.run(command, capture_output=True, timeout=seconds, check=False)
    except subprocess.TimeoutExpired:
        return None
    return finished.stdout


def world_readable(directory: Path) -> None:
    """Lets the container's unprivileged user read everything, and run what its owner may run. Symbolic links are
    left alone, because a venv's interpreter link points into the image."""
    for root, directories, files in os.walk(directory):
        for name in (*directories, *files):
            path = Path(root) / name
            if path.is_symlink():
                continue
            mode = stat.S_IMODE(path.stat().st_mode)
            extra = 0o444
            if path.is_dir() or mode & stat.S_IXUSR:
                extra |= 0o111
            path.chmod(mode | extra)
    directory.chmod(stat.S_IMODE(directory.stat().st_mode) | 0o555)


@dataclass
class DockerEnvironments:
    """Resolves specs and installs locks under `home/environments`, evicting the least recently used environments
    this process has not used once the directory passes the cache limit."""

    image: str
    home: Path
    cache_bytes: int
    used: set[str] = field(default_factory=set)

    def provision(self, action: str, document_name: str, document: dict[str, object], mounts: list[str]) -> bytes | None:
        with tempfile.TemporaryDirectory(prefix="curator-provision-") as temporary:
            work = Path(temporary)
            (work / document_name).write_text(json.dumps(document, sort_keys=True))
            cache = self.home / "uv-cache"
            cache.mkdir(parents=True, exist_ok=True)
            command = [
                "docker", "run", "--rm",
                "--user", f"{os.getuid()}:{os.getgid()}",
                "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                "--env", "HOME=/tmp", "--env", "UV_CACHE_DIR=/cache",
                "--tmpfs", "/tmp:rw,size=1g",
                "--volume", f"{work}:/work:ro",
                "--volume", f"{cache}:/cache",
                *mounts,
                self.image, "/opt/curator/python", "/opt/curator/provision.py", action,
            ]
            return docker_output(command, PROVISION_SECONDS)

    def resolve(self, spec: EnvironmentSpec) -> EnvironmentLock:
        document = {"python": spec.python, "requirements": list(spec.requirements), "exclude_newer": spec.exclude_newer.isoformat()}
        output = self.provision("resolve", "spec.json", document, [])
        try:
            report = ResolveReport.model_validate_json(output or b"")
        except ValidationError:
            return EnvironmentLock(id=spec.id, spec=spec.id, python=spec.python, status="unresolved", pins=(), dropped=spec.requirements, detail="resolution gave no valid report")
        if report.status != "resolved":
            return EnvironmentLock(id=spec.id, spec=spec.id, python=spec.python, status="unresolved", pins=(), dropped=report.dropped, detail=report.detail)
        return EnvironmentLock(id=lock_id(spec.python, report.pins), spec=spec.id, python=spec.python, status="resolved", pins=report.pins, dropped=report.dropped, detail=report.detail)

    def directory(self, lock: EnvironmentLock) -> Path:
        return self.home / "environments" / lock.id

    def installed(self, lock: EnvironmentLock) -> Path | str:
        """The environment's directory, installed on first use, or why it could not be."""
        assert lock.status == "resolved", "only a resolved lock is installed"
        target = self.directory(lock)
        self.used.add(lock.id)
        if (target / READY).is_file():
            (target / READY).touch()
            return target
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
        output = self.provision("install", "lock.json", {"python": lock.python, "pins": list(lock.pins)}, ["--volume", f"{target}:/env"])
        try:
            report = InstallReport.model_validate_json(output or b"")
        except ValidationError:
            return "installation gave no valid report"
        if report.status != "ready":
            return report.detail
        world_readable(target)
        (target / READY).touch()
        self.evict()
        return target

    def evict(self) -> None:
        root = self.home / "environments"
        sizes = {path: sum(item.stat().st_size for item in path.rglob("*") if item.is_file()) for path in root.iterdir() if path.is_dir()}
        total = sum(sizes.values())
        if total <= self.cache_bytes:
            return
        candidates = sorted((path for path in sizes if path.name not in self.used and (path / READY).is_file()), key=lambda path: (path / READY).stat().st_mtime)
        for path in candidates:
            if total <= self.cache_bytes:
                return
            total -= sizes[path]
            shutil.rmtree(path)


def spec_key(spec: EnvironmentSpec, image: str) -> str:
    return hashlib.sha256(json.dumps(["resolve", spec.model_dump(mode="json"), image], sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class RecordedEnvironments:
    inner: DockerEnvironments | None
    store: Store
    run_id: str
    image: str

    def resolve(self, spec: EnvironmentSpec) -> EnvironmentLock:
        key = spec_key(spec, self.image)
        stored = self.store.find_job(key)
        if stored is not None:
            return EnvironmentLock.model_validate_json(stored)
        if self.inner is None:
            raise ReplayMiss(f"no recorded resolution of {spec.id}")
        found = self.inner.resolve(spec)
        self.store.commit_job(self.run_id, key, found.model_dump_json())
        return found


@dataclass(frozen=True)
class GitTrees:
    """Whole trees from a full bare clone kept beside the blobless one, fetched on first use."""

    clone: Path
    repository: str

    def ensure(self) -> None:
        if not (self.clone / "HEAD").is_file():
            full_clone(self.clone, self.repository)

    def export(self, revision: str, directory: Path) -> None:
        self.ensure()
        present = subprocess.run(["git", "-C", str(self.clone), "cat-file", "-e", f"{revision}^{{commit}}"], capture_output=True, check=False)
        if present.returncode != 0:
            subprocess.run(["git", "-C", str(self.clone), "fetch", "--quiet", "origin", revision], capture_output=True, timeout=600, check=False)
        archive = subprocess.run(["git", "-C", str(self.clone), "archive", "--format=tar", revision], capture_output=True, timeout=600, check=True)
        subprocess.run(["tar", "-x", "-C", str(directory)], input=archive.stdout, capture_output=True, check=True)


def stand_in_metadata(meta: Path, project: str | None, plugins: tuple[str, ...]) -> None:
    """The metadata of the project, which is never installed: its name, and its own pytest plugins as entry points so
    pytest registers them."""
    if project is None:
        return
    dist = meta / f"{project.replace('-', '_')}-0.0.0.dist-info"
    dist.mkdir(parents=True)
    (dist / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {project}\nVersion: 0.0.0\n")
    if plugins:
        (dist / "entry_points.txt").write_text("\n".join([f"[{PLUGIN_GROUP}]", *plugins]) + "\n")


VERSION_STAND_IN = 'version = __version__ = "0.0.0"\nversion_tuple = __version_tuple__ = (0, 0, 0)\n'


def lay_version_files(tree: Path) -> None:
    """A stand-in for each version module the build backend would generate and the tree lacks."""
    pyproject = tree / "pyproject.toml"
    if not pyproject.is_file():
        return
    for path in generated_version_files(pyproject.read_text(errors="replace")):
        target = tree / path
        assert tree.resolve() in target.resolve().parents, f"the version file {path} leaves the tree"
        if not target.exists() and target.parent.is_dir():
            target.write_text(VERSION_STAND_IN)


def lay_overlay(tree: Path, overlay: dict[str, bytes | None]) -> None:
    for path, data in sorted(overlay.items()):
        target = tree / path
        assert tree in target.resolve().parents, f"the overlay path {path} leaves the tree"
        if data is None:
            target.unlink(missing_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def comparable(result: SuiteResult) -> tuple[object, ...]:
    return (result.outcome, result.exception, result.detail, result.used)


def failed_results(run: SuiteRun, outcome: ObservationOutcome, detail: str) -> SuiteReport:
    return SuiteReport(results=tuple(SuiteResult(node=probe.target, outcome=outcome, exception=None, detail=detail[:200], used={}) for probe in run.probes))


def observations_of(reports: list[SuiteReport], run: SuiteRun, image: str, runner: str) -> tuple[Observation, ...]:
    assert reports, "a batch runs at least once"
    first = {result.node: result for result in reports[0].results}
    found = []
    for probe in run.probes:
        result = first[probe.target]
        agreeing = sum(1 for report in reports if any(other.node == probe.target and comparable(other) == comparable(result) for other in report.results))
        found.append(
            Observation(
                id=short_id("ob", probe.id, run.revision, run.environment.id, runner),
                probe_id=probe.id,
                revision=run.revision,
                outcome=result.outcome,
                value=None,
                exception=result.exception,
                detail=result.detail,
                lines=(),
                used=result.used,
                harness_sha256=runner,
                image=image,
                environment=run.environment.id,
                repeats=agreeing,
            )
        )
    return tuple(found)


@dataclass(frozen=True)
class DockerTestRunner:
    policy: SuiteSandboxPolicy
    environments: DockerEnvironments
    trees: Trees
    runner: str

    def command(self, work: Path, environment: Path, name: str) -> list[str]:
        return [
            "docker", "run", "--rm", "--name", name,
            "--network", "none",
            "--read-only",
            "--user", "nobody",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--pids-limit", "256",
            "--memory", self.policy.memory,
            "--cpus", self.policy.cpus,
            "--tmpfs", "/tmp:rw,size=512m",
            "--volume", f"{environment}:/env:ro",
            "--volume", f"{work}:/work:ro",
            self.policy.image, "/env/bin/python", "/opt/curator/run_tests.py",
        ]

    def prepare(self, run: SuiteRun, work: Path) -> None:
        tree = work / "tree"
        tree.mkdir()
        self.trees.export(run.revision, tree)
        lay_overlay(tree, run.overlay)
        lay_version_files(tree)
        stand_in_metadata(work / "meta", run.spec.project, run.spec.plugins)
        request = {"nodes": [probe.target for probe in run.probes], "overlay": sorted(run.overlay), "test_seconds": self.policy.test_seconds, "source_root": run.spec.source_root}
        (work / "request.json").write_text(json.dumps(request, sort_keys=True))
        world_readable(work)

    def run_once(self, run: SuiteRun, work: Path, environment: Path) -> SuiteReport:
        name = f"curator-tests-{uuid.uuid4().hex[:12]}"
        output = docker_output(self.command(work, environment, name), self.policy.batch_seconds + STARTUP_SECONDS)
        subprocess.run(["docker", "rm", "--force", name], capture_output=True, check=False)
        if output is None:
            return failed_results(run, "timeout", f"the batch ran past {self.policy.batch_seconds} seconds")
        try:
            report = SuiteReport.model_validate_json(output)
        except ValidationError:
            return failed_results(run, "harness_error", "the runner gave no valid report")
        if sorted(result.node for result in report.results) != sorted(probe.target for probe in run.probes):
            return failed_results(run, "harness_error", "the runner answered other tests than were asked")
        return report

    def run(self, run: SuiteRun) -> tuple[Observation, ...]:
        environment = self.environments.installed(run.environment)
        if isinstance(environment, str):
            return observations_of([failed_results(run, "harness_error", f"the environment did not install: {environment}")], run, self.policy.image, self.runner)
        with tempfile.TemporaryDirectory(prefix="curator-tests-") as temporary:
            work = Path(temporary) / "work"
            work.mkdir()
            self.prepare(run, work)
            reports = [self.run_once(run, work, environment) for _ in range(self.policy.repeats)]
        return observations_of(reports, run, self.policy.image, self.runner)


def run_key(run: SuiteRun, runner: str, image: str) -> str:
    overlay = sorted((path, hashlib.sha256(data).hexdigest() if data is not None else None) for path, data in run.overlay.items())
    material = json.dumps(["tests", sorted(probe.target for probe in run.probes), run.revision, overlay, run.environment.id, run.spec.project, run.spec.source_root, runner, image])
    return hashlib.sha256(material.encode()).hexdigest()


@dataclass(frozen=True)
class RecordedTestRunner:
    """Answers a test batch from the store's jobs when its key was recorded, else runs it and records the answer.
    With no inner runner it is pure replay."""

    inner: DockerTestRunner | None
    store: Store
    run_id: str
    runner: str
    image: str

    def run(self, run: SuiteRun) -> tuple[Observation, ...]:
        key = run_key(run, self.runner, self.image)
        stored = self.store.find_job(key)
        if stored is None:
            if self.inner is None:
                raise ReplayMiss(f"no recorded test run of {len(run.probes)} tests at {run.revision}")
            found = self.inner.run(run)
            self.store.commit_job(self.run_id, key, json.dumps([item.model_dump(mode="json") for item in found], sort_keys=True))
            return found
        return tuple(Observation.model_validate(item) for item in json.loads(stored))
