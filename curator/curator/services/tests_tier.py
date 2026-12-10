"""The evidence builders of F1 and F2 on the second sandbox tier (docs/curator.md section 7, "The second tier").

Probes are the test functions the fix added or changed. Each revision gets an environment from its own dependency
inputs and date, resolved to exact pins, and its tests run with the fix's test files laid over its tree. The walk runs
the same tests further back, and when a commit's parents differ only where their environments differ, it runs the
parent's code in the commit's environment before it believes the code."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from curator.domain.budget import Meter
from curator.domain.contracts import EvidenceRef, Observation, Probe, ProbeOverlay, short_id, version_id
from curator.domain.dependencies import (
    CONVENTIONAL_DIRECTORY,
    CONVENTIONAL_FILES,
    METADATA_FILES,
    ROOT_REQUIREMENTS,
    RUNNER_FILES,
    EnvironmentLock,
    EnvironmentSpec,
    Interpreter,
    Unresolved,
    environment_spec,
    requirement_includes,
    project_inputs,
)
from curator.domain.evidence_text import lines_of, sha256_of
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.domain.proposal import ChangedTest
from curator.services.observe import PackageFiles, decoded, observe
from curator.services.ports import Environments, GitObjects, Sandbox, SuiteRun, SuiteRunner


READ = "outcome"
SOURCE_LAYOUT = "src"
MOST_DEPENDENCY_FILES = 24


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
class SuiteTools:
    """The adapters the second tier runs on, live or replayed."""

    runner: SuiteRunner
    environments: Environments


@dataclass
class SecondTier:
    """The second tier for one episode: environments by revision, and test runs charged to the episode's meter."""

    runner: SuiteRunner
    environments: Environments
    git: GitObjects
    profile: Profile
    interpreters: tuple[Interpreter, ...]
    image: str
    meter: Meter
    specs: dict[str, EnvironmentSpec | Unresolved] = field(default_factory=dict)
    locks: dict[str, EnvironmentLock | Unresolved] = field(default_factory=dict)

    def spec_at(self, revision: str) -> EnvironmentSpec | Unresolved:
        if revision not in self.specs:
            info = self.git.commit(revision)
            assert info is not None, f"the tests ran at {revision}, which git cannot read"
            inputs = project_inputs(dependency_files(self.git, revision, self.profile), self.profile.test_requirements, self.profile.test_extras, self.profile.name)
            self.specs[revision] = environment_spec(inputs, info.committed_at.date(), self.interpreters, source_root(self.git, revision, self.profile))
        return self.specs[revision]

    def lock_at(self, revision: str) -> EnvironmentLock | Unresolved:
        if revision not in self.locks:
            spec = self.spec_at(revision)
            if isinstance(spec, Unresolved):
                self.locks[revision] = spec
            else:
                started = self.meter.stopwatch()
                lock = self.environments.resolve(spec)
                self.meter.charge_tests(self.meter.stopwatch() - started)
                if lock.status == "unresolved":
                    self.locks[revision] = Unresolved(detail=lock.detail)
                else:
                    self.locks[revision] = lock
        return self.locks[revision]

    def overlay(self, probes: tuple[Probe, ...]) -> dict[str, bytes | None]:
        overlays = {probe.overlay for probe in probes if probe.overlay is not None}
        assert len(overlays) == 1, "a run lays one change's test files over the revision"
        overlay = overlays.pop()
        return {path: self.git.blob(overlay.revision, path) for path in overlay.paths}

    def run_in(self, probes: tuple[Probe, ...], revision: str, lock: EnvironmentLock) -> tuple[Observation, ...]:
        spec = self.spec_at(revision)
        assert not isinstance(spec, Unresolved), "a revision runs only once its own spec resolved"
        started = self.meter.stopwatch()
        found = self.runner.run(SuiteRun(revision=revision, overlay=self.overlay(probes), probes=probes, spec=spec, environment=lock))
        self.meter.charge_tests(self.meter.stopwatch() - started)
        return found

    def observe_overlaid(self, probes: tuple[Probe, ...], revision: str, extra: dict[str, bytes], label: str) -> tuple[Observation, ...]:
        """Every probe at one revision with more files laid over it, such as a partial version of the change, each
        observation named by `label` in place of the revision so it never stands for the revision itself."""
        found: list[Observation] = []
        lock = self.lock_at(revision)
        for overlay in dict.fromkeys(probe.overlay for probe in probes):
            batch = tuple(probe for probe in probes if probe.overlay == overlay)
            if isinstance(lock, Unresolved):
                ran = unresolved_observations(batch, revision, lock.detail, self.image)
            else:
                spec = self.spec_at(revision)
                assert not isinstance(spec, Unresolved), "a revision runs only once its own spec resolved"
                started = self.meter.stopwatch()
                ran = self.runner.run(SuiteRun(revision=revision, overlay={**self.overlay(batch), **extra}, probes=batch, spec=spec, environment=lock))
                self.meter.charge_tests(self.meter.stopwatch() - started)
            found.extend(observation.model_copy(update={"revision": label, "id": short_id("ob", observation.id, label)}) for observation in ran)
        return tuple(found)

    def observe(self, probes: tuple[Probe, ...], revisions: tuple[str, ...]) -> tuple[Observation, ...]:
        """Every probe at every revision, one run per overlay, since each change lays its own test files over the
        revision."""
        found: list[Observation] = []
        for overlay in dict.fromkeys(probe.overlay for probe in probes):
            batch = tuple(probe for probe in probes if probe.overlay == overlay)
            for revision in revisions:
                lock = self.lock_at(revision)
                if isinstance(lock, Unresolved):
                    found.extend(unresolved_observations(batch, revision, lock.detail, self.image))
                else:
                    found.extend(self.run_in(batch, revision, lock))
        return tuple(found)



def second_tier(tools: SuiteTools | None, git: GitObjects, profile: Profile, policy: Policy, meter: Meter) -> SecondTier | None:
    if tools is None:
        return None
    return SecondTier(runner=tools.runner, environments=tools.environments, git=git, profile=profile, interpreters=policy.tests_sandbox.interpreters, image=policy.tests_sandbox.image, meter=meter)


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
