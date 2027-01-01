"""The second sandbox tier for Go: modules downloaded with network into one shared module cache, test runs with none,
and the recording twin of the download. The runs' twin is the Python tier's, keyed by `go_run_key`.

A module version never changes once published, so every revision adds to the same cache and reads it read-only. A test
run compiles in one container and runs in another, each as a non-root user with a read-only root, and the `/build` volume
they share goes after it. What Go compiled is kept in a volume only the first of them mounts. Two runs of concurrent code rarely cover the same lines, so runs agree when their outcome and the kind of
crash do, and an observation keeps the lines every agreeing run covered."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from curator.adapters.tests_sandbox import PROVISION_SECONDS, STARTUP_SECONDS, SuiteReport, SuiteResult, directory_bytes, docker_output, failed_results, folder_owner, lay_overlay, lines_every_run_covered, network_holder, overlay_hashes, world_readable
from curator.domain.contracts import Frozen, Observation, short_id
from curator.domain.go_modules import GoModules, ModuleLock, module_directory
from curator.domain.observed import target_path
from curator.domain.policy import GoSandboxPolicy
from curator.services.ports import ReplayMiss, Store, SuiteRun, Trees

GO_TIER = resources.files("curator").joinpath("sandbox", "go")
RUNNER_FILE = "run_tests.py"
VOLUMES = "curator-go"
BUILD_CACHE = f"{VOLUMES}-cache"
Action = Literal["compile", "run"]


class GoReport(Frozen):
    """One container's answer: every requested test's result in each repeat."""

    runs: tuple[SuiteReport, ...]


def go_runner_sha256() -> str:
    return hashlib.sha256((GO_TIER / RUNNER_FILE).read_bytes()).hexdigest()


def module_folders(home: Path) -> tuple[Path, Path]:
    """The shared module cache, and the marker of each download that finished in it. Neither holds without the other."""
    return home / "go-modules", home / "go-modules-ready"


def delete_build_volumes() -> None:
    """Deletes what Go compiled, and the volume of any batch that was killed."""
    listed = subprocess.run(["docker", "volume", "ls", "--quiet", "--filter", f"name={VOLUMES}"], capture_output=True, text=True, check=True)
    names = listed.stdout.split()
    if names:
        subprocess.run(["docker", "volume", "rm", *names], capture_output=True, check=True)


@dataclass(frozen=True)
class DockerModules:
    """Downloads modules into `home/go-modules`. A marker for each set of module files records that its download
    finished. Once the cache passes its limit it is emptied before the next download."""

    image: str
    home: Path
    cache_bytes: int

    @property
    def cache(self) -> Path:
        return module_folders(self.home)[0]

    def marker(self, modules: GoModules) -> Path:
        return module_folders(self.home)[1] / modules.id

    def make_room(self) -> None:
        folders = module_folders(self.home)
        if self.cache.exists() and directory_bytes(self.cache) > self.cache_bytes:
            for folder in folders:
                shutil.rmtree(folder)
        for folder in folders:
            folder.mkdir(parents=True, exist_ok=True)

    def command(self, work: Path) -> list[str]:
        return [
            "docker", "run", "--rm", "--network", f"container:{network_holder(self.image)}",
            "--user", folder_owner(),
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--tmpfs", "/tmp:rw,size=1g",
            "--volume", f"{work}:/work:ro",
            "--volume", f"{self.cache}:/modules",
            self.image, "python3", "/opt/curator/provision.py",
        ]

    def resolve(self, modules: GoModules) -> ModuleLock:
        self.make_room()
        with tempfile.TemporaryDirectory(prefix="curator-modules-") as temporary:
            work = Path(temporary)
            lay_overlay(work, {f"tree/{path}": text.encode() for path, text in modules.files.items()})
            (work / "request.json").write_text(json.dumps({"directories": list(modules.directories)}))
            output = docker_output(self.command(work), PROVISION_SECONDS)
        try:
            lock = ModuleLock.model_validate_json(output or b"")
        except ValidationError:
            return ModuleLock(status="unresolved", detail="the download gave no valid report")
        if lock.status == "resolved":
            self.marker(modules).touch()
        return lock

    def installed(self, modules: GoModules) -> str | None:
        """Why the modules are not in the cache after a download when one is needed, or None when they are."""
        if self.marker(modules).is_file():
            return None
        lock = self.resolve(modules)
        if lock.status == "resolved":
            return None
        return lock.detail


def modules_key(modules: GoModules, image: str) -> str:
    return hashlib.sha256(json.dumps(["go modules", modules.id, image]).encode()).hexdigest()


@dataclass(frozen=True)
class RecordedModules:
    inner: DockerModules | None
    store: Store
    run_id: str
    image: str

    def resolve(self, modules: GoModules) -> ModuleLock:
        key = modules_key(modules, self.image)
        stored = self.store.find_job(key)
        if stored is not None:
            return ModuleLock.model_validate_json(stored)
        if self.inner is None:
            raise ReplayMiss(f"no recorded download of {modules.id}")
        found = self.inner.resolve(modules)
        self.store.commit_job(self.run_id, key, found.model_dump_json())
        return found


def go_observations(reports: tuple[SuiteReport, ...], run: SuiteRun[GoModules], image: str, runner: str) -> tuple[Observation, ...]:
    assert reports, "a batch runs at least once"
    found = []
    for probe in run.probes:
        results = [next(result for result in report.results if result.node == probe.target) for report in reports]
        first = results[0]
        agreeing = [result for result in results if (result.outcome, result.exception) == (first.outcome, first.exception)]
        found.append(
            Observation(
                id=short_id("ob", probe.id, run.revision, run.setting.id, runner),
                probe_id=probe.id,
                revision=run.revision,
                outcome=first.outcome,
                value=None,
                exception=first.exception,
                detail=first.detail,
                lines=(),
                used=lines_every_run_covered(agreeing),
                harness_sha256=runner,
                image=image,
                environment=run.setting.id,
                repeats=len(agreeing),
            )
        )
    return tuple(found)


def test_directories(run: SuiteRun[GoModules]) -> dict[str, str]:
    """The module directory that holds each requested test."""
    found: dict[str, str] = {}
    for probe in run.probes:
        directory = module_directory(target_path(probe), tuple(run.setting.names))
        assert directory is not None, f"the setting was made for a batch that holds {probe.target}"
        found[probe.target] = directory
    return found


@dataclass(frozen=True)
class DockerGoRunner:
    policy: GoSandboxPolicy
    modules: DockerModules
    trees: Trees
    runner: str

    def command(self, work: Path, name: str, action: Action) -> list[str]:
        command = [
            "docker", "run", "--rm", "--name", name,
            "--network", "none",
            "--read-only",
            "--user", "nobody",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--pids-limit", "2048",
            "--memory", self.policy.memory,
            "--cpus", self.policy.cpus,
            "--tmpfs", "/tmp:rw,size=512m",
            "--mount", f"type=volume,source={name},destination=/build",
            "--volume", f"{self.modules.cache}:/modules:ro",
            "--volume", f"{work}:/work:ro",
        ]
        if action == "compile":
            command += ["--mount", f"type=volume,source={BUILD_CACHE},destination=/cache"]
        return [*command, self.policy.image, "python3", "/opt/curator/run_tests.py", action]

    def prepare(self, run: SuiteRun[GoModules], work: Path) -> None:
        tree = work / "tree"
        tree.mkdir()
        self.trees.export(run.revision, tree)
        lay_overlay(tree, run.overlay)
        request = {
            "nodes": [probe.target for probe in run.probes],
            "names": run.setting.names,
            "directories": test_directories(run),
            "repeats": self.policy.repeats,
            "test_seconds": self.policy.test_seconds,
            "batch_seconds": self.policy.batch_seconds,
            "compile_seconds": self.policy.compile_seconds,
            "cache_bytes": self.policy.cache_bytes,
        }
        (work / "request.json").write_text(json.dumps(request, sort_keys=True))
        world_readable(work)

    def finished(self, work: Path, name: str, action: Action, seconds: int) -> bytes | None:
        output = docker_output(self.command(work, name, action), seconds)
        subprocess.run(["docker", "rm", "--force", name], capture_output=True, check=False)
        return output

    def answered(self, run: SuiteRun[GoModules], work: Path) -> tuple[SuiteReport, ...]:
        name = f"{VOLUMES}-{uuid.uuid4().hex[:12]}"
        try:
            if self.finished(work, name, "compile", self.policy.compile_seconds + STARTUP_SECONDS) is None:
                return (failed_results(run, "timeout", f"the tests did not compile in {self.policy.compile_seconds} seconds"),)
            output = self.finished(work, name, "run", self.policy.batch_seconds + self.policy.test_seconds + STARTUP_SECONDS)
        finally:
            subprocess.run(["docker", "volume", "rm", "--force", name], capture_output=True, check=False)
        if output is None:
            return (failed_results(run, "timeout", f"the batch ran past {self.policy.batch_seconds} seconds"),)
        try:
            report = GoReport.model_validate_json(output)
        except ValidationError:
            return (failed_results(run, "harness_error", "the runner gave no valid report"),)
        asked = sorted(probe.target for probe in run.probes)
        if not report.runs or any(sorted(result.node for result in single.results) != asked for single in report.runs):
            return (failed_results(run, "harness_error", "the runner answered other tests than were asked"),)
        return report.runs

    def run(self, run: SuiteRun[GoModules]) -> tuple[Observation, ...]:
        missing = self.modules.installed(run.setting)
        if missing is not None:
            return go_observations((failed_results(run, "harness_error", f"the modules did not download: {missing}"),), run, self.policy.image, self.runner)
        with tempfile.TemporaryDirectory(prefix="curator-go-") as temporary:
            work = Path(temporary) / "work"
            work.mkdir()
            self.prepare(run, work)
            reports = self.answered(run, work)
        return go_observations(reports, run, self.policy.image, self.runner)


def go_run_key(run: SuiteRun[GoModules], runner: str, image: str) -> str:
    material = ["go tests", sorted(probe.target for probe in run.probes), run.revision, overlay_hashes(run.overlay), run.setting.id, runner, image]
    return hashlib.sha256(json.dumps(material).encode()).hexdigest()
