"""The evidence builders of F1 and F2 on the second sandbox tier (docs/curator.md section 7, "The second tier").

Probes are the test functions the fix added or changed. Each revision gets an environment from its own dependency
inputs and date, resolved to exact pins, and its tests run with the fix's test files laid over its tree. The walk runs
the same tests further back, and when a commit's parents differ only where their environments differ, it runs the
parent's code in the commit's environment before it believes the code."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from datetime import datetime

from curator.domain.attribution import History, Limits, WalkEnd, combine, walk
from curator.domain.budget import Meter
from curator.domain.contracts import Attribution, EvidenceRef, Observation, Probe, ProbeOverlay, PullSnapshot, short_id, version_id
from curator.domain.dependencies import (
    CONVENTIONAL_DIRECTORY,
    CONVENTIONAL_FILES,
    METADATA_FILES,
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
from curator.domain.observed import deciding, same_value
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.domain.proposal import ChangedTest, changed_tests
from curator.services.observe import PackageFiles, decoded, observe, pull_for, under
from curator.services.ports import CommitInfo, Environments, GitObjects, Sandbox, SourceReader, SuiteRun, SuiteRunner


READ = "outcome"
SOURCE_LAYOUT = "src"
MOST_DEPENDENCY_FILES = 24


def dependency_files(git: GitObjects, revision: str, profile: Profile) -> dict[str, str]:
    """The files a revision's environment is read from, with the requirement files they include."""
    pending = [*METADATA_FILES, *RUNNER_FILES, *CONVENTIONAL_FILES, *profile.test_requirements]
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


def propose_tests(fix: PullSnapshot, base: str, head: str, git: GitObjects, profile: Profile, policy: Policy) -> tuple[Probe, ...]:
    """The test functions the fix added, then those it changed, across its test files, at most the policy's count.
    The overlay is every file the fix changed under the profile's test roots."""
    overlay = ProbeOverlay(revision=head, paths=tuple(sorted(changed.path for changed in fix.files if under(changed.path, profile.test_roots))))
    found: list[tuple[ChangedTest, bytes]] = []
    for changed in fix.files:
        if not changed.path.endswith(".py") or not under(changed.path, profile.test_roots):
            continue
        data = git.blob(head, changed.path)
        if data is None:
            continue
        found.extend((test, data) for test in changed_tests(changed.path, decoded(git.blob(base, changed.path)), data.decode("utf-8", errors="replace")))
    ordered = [item for item in found if item[0].added] + [item for item in found if not item[0].added]
    return tuple(probe_for_test(test, fix.repository, head, data, overlay) for test, data in ordered[: policy.budget.probes])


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
            inputs = project_inputs(dependency_files(self.git, revision, self.profile), self.profile.test_requirements, self.profile.name)
            self.specs[revision] = environment_spec(inputs, info.committed_at.date(), self.interpreters, source_root(self.git, revision, self.profile))
        return self.specs[revision]

    def lock_at(self, revision: str) -> EnvironmentLock | Unresolved:
        if revision not in self.locks:
            spec = self.spec_at(revision)
            if isinstance(spec, Unresolved):
                self.locks[revision] = spec
            else:
                started = time.perf_counter()
                lock = self.environments.resolve(spec)
                self.meter.charge_tests(time.perf_counter() - started)
                if lock.status == "unresolved":
                    self.locks[revision] = Unresolved(detail=lock.detail)
                else:
                    self.locks[revision] = lock
        return self.locks[revision]

    def overlay(self, probes: tuple[Probe, ...]) -> dict[str, bytes | None]:
        overlays = {probe.overlay for probe in probes if probe.overlay is not None}
        assert len(overlays) == 1, "every test probe of an episode shares the fix's overlay"
        overlay = overlays.pop()
        return {path: self.git.blob(overlay.revision, path) for path in overlay.paths}

    def run_in(self, probes: tuple[Probe, ...], revision: str, lock: EnvironmentLock) -> tuple[Observation, ...]:
        spec = self.spec_at(revision)
        assert not isinstance(spec, Unresolved), "a revision runs only once its own spec resolved"
        started = time.perf_counter()
        found = self.runner.run(SuiteRun(revision=revision, overlay=self.overlay(probes), probes=probes, spec=spec, environment=lock))
        self.meter.charge_tests(time.perf_counter() - started)
        return found

    def observe(self, probes: tuple[Probe, ...], revisions: tuple[str, ...]) -> tuple[Observation, ...]:
        found: list[Observation] = []
        for revision in revisions:
            lock = self.lock_at(revision)
            if isinstance(lock, Unresolved):
                found.extend(unresolved_observations(probes, revision, lock.detail, self.image))
            else:
                found.extend(self.run_in(probes, revision, lock))
        return tuple(found)

    def always_relevant(self, revision: str) -> frozenset[str]:
        return frozenset((*METADATA_FILES, *RUNNER_FILES, *CONVENTIONAL_FILES, *self.profile.test_requirements, *dependency_files(self.git, revision, self.profile)))


@dataclass
class SuiteHistoryView:
    probe: Probe
    shared: SuiteHistory

    def observe(self, commit: str) -> Observation:
        return self.shared.batch(commit)[self.probe.id]

    def parents(self, commit: str) -> tuple[str, ...]:
        return self.shared.commit(commit).parents

    def changed(self, commit: str, parent: str) -> tuple[str, ...]:
        return self.shared.tier.git.changed_paths(commit, parent)

    def committed_at(self, commit: str) -> datetime:
        return self.shared.commit(commit).committed_at

    def confounded(self, commit: str, parent: str) -> bool:
        return self.shared.confounded(commit, parent, self.probe)


@dataclass
class SuiteHistory:
    """The walk's view of history for test probes. Batches run every walking probe at once and are shared."""

    probes: tuple[Probe, ...]
    tier: SecondTier
    start: str
    batches: dict[str, dict[str, Observation]] = field(default_factory=dict)
    crossed: dict[tuple[str, str], dict[str, Observation]] = field(default_factory=dict)
    commits: dict[str, CommitInfo] = field(default_factory=dict)

    def batch(self, commit: str) -> dict[str, Observation]:
        """The tests at one commit in its own environment. A test that environment cannot run, because it errors or
        is not found, runs again in the environment of the walk's start, and that result stands when it decides."""
        if commit not in self.batches:
            found = {item.probe_id: item for item in self.tier.observe(self.probes, (commit,))}
            stuck = tuple(probe for probe in self.probes if not deciding(found[probe.id]))
            start, own = self.tier.lock_at(self.start), self.tier.lock_at(commit)
            readable = not isinstance(self.tier.spec_at(commit), Unresolved)
            if stuck and readable and not isinstance(start, Unresolved) and (isinstance(own, Unresolved) or own.id != start.id):
                for item in self.tier.run_in(stuck, commit, start):
                    if deciding(item):
                        found[item.probe_id] = item
            self.batches[commit] = found
        return self.batches[commit]

    def commit(self, sha: str) -> CommitInfo:
        if sha not in self.commits:
            info = self.tier.git.commit(sha)
            assert info is not None, f"the walk reached {sha}, which git cannot read"
            self.commits[sha] = info
        return self.commits[sha]

    def confounded(self, commit: str, parent: str, probe: Probe) -> bool:
        """Whether the parent's code, run in the commit's environment, gives the commit's value."""
        mine, theirs = self.tier.lock_at(commit), self.tier.lock_at(parent)
        if isinstance(mine, Unresolved) or isinstance(theirs, Unresolved) or mine.id == theirs.id:
            return False
        key = (parent, mine.id)
        if key not in self.crossed:
            self.crossed[key] = {item.probe_id: item for item in self.tier.run_in(self.probes, parent, mine)}
        return same_value(self.crossed[key][probe.id], self.batch(commit)[probe.id])

    def view(self, probe: Probe) -> History:
        return SuiteHistoryView(probe=probe, shared=self)


def attribute_tests(probes: tuple[Probe, ...], start: str, tier: SecondTier, sources: SourceReader, repository: str, limits: Limits) -> Attribution:
    """Walks back from the fix's base for every discriminating test, then maps the commit to its pull request."""
    shared = SuiteHistory(probes=probes, tier=tier, start=start)
    always = tier.always_relevant(start)
    ends: tuple[WalkEnd, ...] = tuple(walk(start, probe.target.split("::", 1)[0], always, shared.view(probe), limits) for probe in probes)
    found = combine(ends, tuple(probe.id for probe in probes), len(shared.batches))
    if found.commit is None:
        return found
    return found.model_copy(update={"pull": pull_for(found.commit, found.path, tier.git, sources, repository)})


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
