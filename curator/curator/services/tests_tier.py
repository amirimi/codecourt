"""The evidence builders of F1 and F2 on the second sandbox tier (docs/curator.md section 7, "The second tier").

Probes are the test functions the fix added or changed, run with the fix's test files laid over each revision's tree.
A Python revision runs in an environment resolved to exact pins from its own dependency files and date, and a Go
revision in the modules its own `go.mod` and `go.sum` name."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import assert_never

from curator.domain.budget import Meter
from curator.domain.contracts import EvidenceRef, Observation, Probe, ProbeOverlay, short_id, version_id
from curator.domain.dependencies import (
    CONVENTIONAL_DIRECTORY,
    CONVENTIONAL_FILES,
    METADATA_FILES,
    ROOT_REQUIREMENTS,
    RUNNER_FILES,
    EnvironmentSpec,
    Interpreter,
    Unresolved,
    environment_spec,
    requirement_includes,
    project_inputs,
)
from curator.domain.evidence_text import lines_of, sha256_of
from curator.domain.go_modules import GoModules, ModuleLock, go_modules, is_module_file
from curator.domain.observed import target_path
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.domain.proposal import ChangedTest
from curator.services.observe import PackageFiles, decoded, observe
from curator.services.ports import Environments, GitObjects, ModuleDownloads, PythonSetting, Sandbox, Settings, SuiteRun, SuiteRunner


READ = "outcome"
SOURCE_LAYOUT = "src"
MOST_DEPENDENCY_FILES = 24
WHOLE_REPOSITORY = "."


def dependency_files(git: GitObjects, revision: str, profile: Profile) -> dict[str, str]:
    """The files a revision's environment is read from, with the requirement files they include."""
    pending = [*METADATA_FILES, *RUNNER_FILES, ROOT_REQUIREMENTS, *CONVENTIONAL_FILES, *profile.test_requirements]
    pending.extend(path for path in git.paths(revision, CONVENTIONAL_DIRECTORY) if path.endswith(".txt"))
    files: dict[str, str] = {}
    tried: set[str] = set()
    while pending and len(tried) < MOST_DEPENDENCY_FILES:
        path = pending.pop(0)
        if path in tried:
            continue
        tried.add(path)
        text = decoded(git.blob(revision, path))
        if text is None:
            continue
        files[path] = text
        pending.extend(requirement_includes(path, text))
    return files


def source_root(git: GitObjects, revision: str, profile: Profile) -> str:
    if any(root.startswith(f"{SOURCE_LAYOUT}/") and git.paths(revision, root) for root in profile.package_roots):
        return SOURCE_LAYOUT
    return ""


def probe_for_test(test: ChangedTest, repository: str, head: str, data: bytes, overlay: ProbeOverlay) -> Probe:
    """A test probe whose origin is the test's own lines in the blob version `build` records for the fix's head."""
    lines = lines_of(data.decode("utf-8", errors="replace"))[test.start - 1:test.end]
    path = test.node.split("::", 1)[0]
    reference = EvidenceRef(
        version_id=version_id("git", repository, "blob", f"{path}@{head}", hashlib.sha256(data).hexdigest()),
        start=test.start,
        end=test.end,
        sha256=sha256_of("".join(lines)),
    )
    return Probe(
        id=short_id("pt", test.node, head),
        tier="tests",
        target=test.node,
        args=(),
        self_attrs={},
        read=READ,
        asserted=None,
        origin="test_diff",
        origin_ref=reference,
        overlay=overlay,
    )


def unresolved_observations(probes: tuple[Probe, ...], revision: str, detail: str, image: str) -> tuple[Observation, ...]:
    return tuple(
        Observation(
            id=short_id("ob", probe.id, revision, "unresolved"),
            probe_id=probe.id,
            revision=revision,
            outcome="harness_error",
            value=None,
            exception=None,
            detail=f"the environment did not resolve: {detail}"[:200],
            lines=(),
            used={},
            harness_sha256="none",
            image=image,
            environment=None,
            repeats=0,
        )
        for probe in probes
    )


@dataclass(frozen=True)
class PythonSuite:
    """The adapters a Python project's tests run on, live or replayed."""

    runner: SuiteRunner[PythonSetting]
    environments: Environments


@dataclass(frozen=True)
class GoSuite:
    """The adapters a Go project's tests run on, live or replayed."""

    runner: SuiteRunner[GoModules]
    modules: ModuleDownloads


SuiteTools = PythonSuite | GoSuite


@dataclass
class PythonSettings:
    """Each revision's environment, from its own dependency files and date, its resolution charged to the meter."""

    environments: Environments
    git: GitObjects
    profile: Profile
    interpreters: tuple[Interpreter, ...]
    meter: Meter
    found: dict[str, PythonSetting | Unresolved] = field(default_factory=dict)

    def spec_at(self, revision: str) -> EnvironmentSpec | Unresolved:
        info = self.git.commit(revision)
        assert info is not None, f"the tests ran at {revision}, which git cannot read"
        inputs = project_inputs(dependency_files(self.git, revision, self.profile), self.profile.test_requirements, self.profile.test_extras, self.profile.name)
        return environment_spec(inputs, info.committed_at.date(), self.interpreters, source_root(self.git, revision, self.profile))

    def resolved(self, revision: str) -> PythonSetting | Unresolved:
        spec = self.spec_at(revision)
        if isinstance(spec, Unresolved):
            return spec
        started = self.meter.stopwatch()
        lock = self.environments.resolve(spec)
        self.meter.charge_tests(self.meter.stopwatch() - started)
        if lock.status == "unresolved":
            return Unresolved(detail=lock.detail)
        return PythonSetting(spec=spec, environment=lock)

    def at(self, revision: str, probes: tuple[Probe, ...]) -> PythonSetting | Unresolved:
        if revision not in self.found:
            self.found[revision] = self.resolved(revision)
        return self.found[revision]


@dataclass
class GoSettings:
    """The Go modules that hold a batch's tests at each revision, their download charged to the meter."""

    downloads: ModuleDownloads
    git: GitObjects
    go: str
    meter: Meter
    files: dict[str, dict[str, str]] = field(default_factory=dict)
    locks: dict[str, ModuleLock] = field(default_factory=dict)

    def module_files(self, revision: str) -> dict[str, str]:
        if revision not in self.files:
            found: dict[str, str] = {}
            for path in self.git.paths(revision, WHOLE_REPOSITORY):
                if is_module_file(path):
                    text = decoded(self.git.blob(revision, path))
                    assert text is not None, f"git lists {path} at {revision} and cannot read it"
                    found[path] = text
            self.files[revision] = found
        return self.files[revision]

    def at(self, revision: str, probes: tuple[Probe, ...]) -> GoModules | Unresolved:
        modules = go_modules(self.module_files(revision), tuple(sorted({target_path(probe) for probe in probes})), self.go)
        if isinstance(modules, Unresolved):
            return modules
        if modules.id not in self.locks:
            started = self.meter.stopwatch()
            self.locks[modules.id] = self.downloads.resolve(modules)
            self.meter.charge_tests(self.meter.stopwatch() - started)
        lock = self.locks[modules.id]
        if lock.status == "unresolved":
            return Unresolved(detail=lock.detail)
        return modules


@dataclass
class SecondTier[Setting]:
    """The second tier for one episode: each revision's tests run in their own setting, charged to the meter."""

    runner: SuiteRunner[Setting]
    settings: Settings[Setting]
    git: GitObjects
    image: str
    meter: Meter

    def overlay(self, probes: tuple[Probe, ...]) -> dict[str, bytes | None]:
        overlays = {probe.overlay for probe in probes if probe.overlay is not None}
        assert len(overlays) == 1, "a run lays one change's test files over the revision"
        overlay = overlays.pop()
        return {path: self.git.blob(overlay.revision, path) for path in overlay.paths}

    def run_batch(self, batch: tuple[Probe, ...], revision: str, extra: dict[str, bytes]) -> tuple[Observation, ...]:
        setting = self.settings.at(revision, batch)
        if isinstance(setting, Unresolved):
            return unresolved_observations(batch, revision, setting.detail, self.image)
        started = self.meter.stopwatch()
        found = self.runner.run(SuiteRun(revision=revision, overlay={**self.overlay(batch), **extra}, probes=batch, setting=setting))
        self.meter.charge_tests(self.meter.stopwatch() - started)
        return found

    def observe_overlaid(self, probes: tuple[Probe, ...], revision: str, extra: dict[str, bytes], label: str) -> tuple[Observation, ...]:
        """Every probe at one revision with more files laid over it, such as a partial version of the change, each
        observation named by `label` in place of the revision so it never stands for the revision itself."""
        found: list[Observation] = []
        for batch in by_overlay(probes):
            ran = self.run_batch(batch, revision, extra)
            found.extend(observation.model_copy(update={"revision": label, "id": short_id("ob", observation.id, label)}) for observation in ran)
        return tuple(found)

    def observe(self, probes: tuple[Probe, ...], revisions: tuple[str, ...]) -> tuple[Observation, ...]:
        """Every probe at every revision, one run per overlay, since each change lays its own test files over the
        revision."""
        found: list[Observation] = []
        for batch in by_overlay(probes):
            for revision in revisions:
                found.extend(self.run_batch(batch, revision, {}))
        return tuple(found)


def by_overlay(probes: tuple[Probe, ...]) -> tuple[tuple[Probe, ...], ...]:
    return tuple(tuple(probe for probe in probes if probe.overlay == overlay) for overlay in dict.fromkeys(probe.overlay for probe in probes))


def second_tier(tools: SuiteTools | None, git: GitObjects, profile: Profile, policy: Policy, meter: Meter) -> SecondTier | None:
    match tools:
        case None:
            return None
        case PythonSuite():
            python = PythonSettings(environments=tools.environments, git=git, profile=profile, interpreters=policy.tests_sandbox.interpreters, meter=meter)
            return SecondTier(runner=tools.runner, settings=python, git=git, image=policy.tests_sandbox.image, meter=meter)
        case GoSuite():
            go = GoSettings(downloads=tools.modules, git=git, go=policy.go_sandbox.go, meter=meter)
            return SecondTier(runner=tools.runner, settings=go, git=git, image=policy.go_sandbox.image, meter=meter)
        case _:
            assert_never(tools)


def observe_probes(probes: tuple[Probe, ...], revisions: tuple[str, ...], sandbox: Sandbox, files: PackageFiles, tier: SecondTier | None) -> tuple[Observation, ...]:
    """Every probe at every revision, each tier on its own runner."""
    harness = tuple(probe for probe in probes if probe.tier == "harness")
    tests = tuple(probe for probe in probes if probe.tier == "tests")
    found: list[Observation] = []
    if harness:
        found.extend(observe(harness, revisions, sandbox, files))
    if tests:
        assert tier is not None, "test probes are observed only where the second tier runs"
        found.extend(tier.observe(tests, revisions))
    return tuple(found)
