"""The evidence builders of F1 and F2 (docs/curator.md section 7): propose probes from the fix's tests, observe them
at pinned revisions in the sandbox, tell discriminating probes from controls, and attribute the behaviour to the
commit that began it and the pull request that commit belongs to."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePosixPath

from curator.domain.attribution import History, Limits, WalkEnd, combine, walk
from curator.domain.budget import Meter
from curator.domain.contracts import Attribution, EvidenceRef, Observation, Probe, PullSnapshot, sha256_text, short_id, version_id
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.domain.proposal import ProposedCall, added_lines, changed_members, proposed_calls
from curator.services.ports import CommitInfo, GitObjects, ProbeRun, Sandbox, SourceReader


MERGE_MESSAGE = re.compile(r"^Merge pull request #(\d+)")
SIGNATURE_ERRORS = frozenset({"TypeError", "AttributeError", "NameError"})
DECIDING = ("value", "raised")


def target_path(probe: Probe) -> str:
    return probe.target.partition("::")[0]


def decoded(data: bytes | None) -> str | None:
    if data is None:
        return None
    return data.decode("utf-8", errors="replace")


def under(path: str, roots: tuple[str, ...]) -> bool:
    return any(path == root or path.startswith(f"{root.rstrip('/')}/") for root in roots)


@dataclass(frozen=True)
class PackageFiles:
    """The Python files of a target's package at one revision: everything the harness may follow an import into."""

    git: GitObjects
    roots: tuple[str, ...]

    def root_for(self, path: str) -> str:
        for root in self.roots:
            if under(path, (root,)):
                return root
        return str(PurePosixPath(path).parent)

    def files(self, revision: str, targets: tuple[str, ...]) -> dict[str, bytes]:
        found: dict[str, bytes] = {}
        for root in sorted({self.root_for(path) for path in targets}):
            for path in self.git.paths(revision, root):
                if not path.endswith(".py") or path in found:
                    continue
                data = self.git.blob(revision, path)
                if data is not None:
                    found[path] = data
        return found


@dataclass(frozen=True)
class MeteredSandbox:
    """Charges the episode's meter for the seconds each batch takes."""

    inner: Sandbox
    meter: Meter

    def observe(self, run: ProbeRun) -> tuple[Observation, ...]:
        started = time.perf_counter()
        found = self.inner.observe(run)
        self.meter.charge_sandbox(time.perf_counter() - started)
        return found


def probe_id(target: str, args: tuple[object, ...], read: str) -> str:
    return short_id("pr", target, json.dumps(list(args), sort_keys=True), read)


def probe_from(call: ProposedCall, repository: str, path: str, head: str, source: str) -> Probe:
    lines = source.splitlines()[call.start - 1:call.end]
    reference = EvidenceRef(
        version_id=version_id("git", repository, "blob", f"{path}@{head}", head),
        start=call.start,
        end=call.end,
        sha256=sha256_text("\n".join(lines)),
    )
    return Probe(
        id=probe_id(call.target, call.args, "return"),
        target=call.target,
        args=call.args,
        self_attrs={},
        read="return",
        asserted=call.asserted,
        origin="test_diff",
        origin_ref=reference,
    )


def changed_targets(fix: PullSnapshot, base: str, head: str, git: GitObjects, profile: Profile) -> dict[str, str]:
    """Each function the fix changed outside its tests, by simple name. A name two files share is left out."""
    targets: dict[str, str] = {}
    shared: set[str] = set()
    for changed in fix.files:
        if not changed.path.endswith(".py") or under(changed.path, profile.test_roots):
            continue
        after = decoded(git.blob(head, changed.path))
        if after is None:
            continue
        for member in changed_members(decoded(git.blob(base, changed.path)), after):
            simple = member.split(".")[-1]
            if simple in targets:
                shared.add(simple)
            targets[simple] = f"{changed.path}::{member}"
    return {name: target for name, target in targets.items() if name not in shared}


def propose_probes(fix: PullSnapshot, base: str, head: str, git: GitObjects, profile: Profile, policy: Policy) -> tuple[Probe, ...]:
    """Probes from every test file the fix changed, read at its head: its own rows first, at most the policy's count."""
    targets = changed_targets(fix, base, head, git, profile)
    if not targets:
        return ()
    probes: list[Probe] = []
    for changed in fix.files:
        if not changed.path.endswith(".py") or not under(changed.path, profile.test_roots):
            continue
        source = decoded(git.blob(head, changed.path))
        if source is None:
            continue
        added = added_lines(decoded(git.blob(base, changed.path)), source)
        for call in proposed_calls(source, targets, added, policy.budget.probes):
            probes.append(probe_from(call, fix.repository, changed.path, head, source))
    unique = {probe.id: probe for probe in probes}
    return tuple(unique.values())[: policy.budget.probes]


def observe(probes: tuple[Probe, ...], revisions: tuple[str, ...], sandbox: Sandbox, files: PackageFiles) -> tuple[Observation, ...]:
    """Every probe at every revision, one batch per revision."""
    targets = tuple(sorted({target_path(probe) for probe in probes}))
    found: list[Observation] = []
    for revision in revisions:
        found.extend(sandbox.observe(ProbeRun(revision=revision, files=files.files(revision, targets), probes=probes)))
    return tuple(found)


def deciding(observation: Observation) -> bool:
    if observation.outcome not in DECIDING:
        return False
    return observation.outcome == "value" or observation.exception not in SIGNATURE_ERRORS


def same_value(left: Observation, right: Observation) -> bool:
    return (left.outcome, left.value, left.exception) == (right.outcome, right.value, right.exception)


@dataclass(frozen=True)
class Classified:
    discriminating: tuple[Probe, ...]
    controls: tuple[Probe, ...]


def at(observations: tuple[Observation, ...], probe: Probe, revision: str) -> Observation | None:
    return next((item for item in observations if item.probe_id == probe.id and item.revision == revision), None)


def classify(probes: tuple[Probe, ...], observations: tuple[Observation, ...], base: str, head: str) -> Classified:
    """Discriminating: the value differs between base and head and both decide. A control: the two are equal."""
    discriminating: list[Probe] = []
    controls: list[Probe] = []
    for probe in probes:
        before = at(observations, probe, base)
        after = at(observations, probe, head)
        if before is None or after is None:
            continue
        if same_value(before, after):
            controls.append(probe)
        elif deciding(before) and deciding(after):
            discriminating.append(probe)
    return Classified(discriminating=tuple(discriminating), controls=tuple(controls))


@dataclass
class BatchHistory:
    """The walk's view of history for one probe. Batches run every walking probe at once and are shared."""

    probe: Probe
    shared: SharedHistory

    def observe(self, commit: str) -> Observation:
        return self.shared.batch(commit)[self.probe.id]

    def parents(self, commit: str) -> tuple[str, ...]:
        return self.shared.commit(commit).parents

    def changed(self, commit: str, parent: str) -> tuple[str, ...]:
        return self.shared.git.changed_paths(commit, parent)

    def committed_at(self, commit: str) -> datetime:
        return self.shared.commit(commit).committed_at


@dataclass
class SharedHistory:
    probes: tuple[Probe, ...]
    sandbox: Sandbox
    files: PackageFiles
    git: GitObjects
    batches: dict[str, dict[str, Observation]] = field(default_factory=dict)
    commits: dict[str, CommitInfo] = field(default_factory=dict)

    def batch(self, commit: str) -> dict[str, Observation]:
        if commit not in self.batches:
            found = observe(self.probes, (commit,), self.sandbox, self.files)
            self.batches[commit] = {item.probe_id: item for item in found}
        return self.batches[commit]

    def commit(self, sha: str) -> CommitInfo:
        if sha not in self.commits:
            info = self.git.commit(sha)
            assert info is not None, f"the walk reached {sha}, which git cannot read"
            self.commits[sha] = info
        return self.commits[sha]

    def view(self, probe: Probe) -> History:
        return BatchHistory(probe=probe, shared=self)


def attribute(probes: tuple[Probe, ...], start: str, sandbox: Sandbox, files: PackageFiles, git: GitObjects, sources: SourceReader, repository: str, limits: Limits) -> Attribution:
    """Walks back from the fix's base for every discriminating probe, then maps the commit to its pull request."""
    shared = SharedHistory(probes=probes, sandbox=sandbox, files=files, git=git)
    ends: tuple[WalkEnd, ...] = tuple(walk(start, target_path(probe), shared.view(probe), limits) for probe in probes)
    found = combine(ends, tuple(probe.id for probe in probes), len(shared.batches))
    if found.commit is None:
        return found
    return found.model_copy(update={"pull": pull_for(found.commit, found.path, git, sources, repository)})


def merge_number(info: CommitInfo) -> int | None:
    if len(info.parents) < 2:
        return None
    matched = MERGE_MESSAGE.match(info.message)
    if matched is None:
        return None
    return int(matched.group(1))


def pull_contains(number: int, merge: CommitInfo, commit: str, git: GitObjects) -> bool:
    """Whether the commit is in `refs/pull/<n>/head`'s history beyond the base it was merged onto."""
    head = git.pull_head(number)
    if head is None:
        return False
    if head == commit:
        return True
    base = git.merge_base(head, merge.parents[0])
    if base is None:
        return False
    return commit in git.commits_between(base, head)


def pull_for(commit: str, path: tuple[str, ...], git: GitObjects, sources: SourceReader, repository: str) -> int | None:
    """The pull request a commit belongs to: by pull head membership, then the commit-to-pulls endpoint, then the
    message of the merge the walk crossed."""
    merges: list[tuple[int, CommitInfo]] = []
    for sha in path:
        info = git.commit(sha)
        if info is None:
            continue
        number = merge_number(info)
        if number is not None:
            merges.append((number, info))
    for number, info in merges:
        if pull_contains(number, info, commit, git):
            return number
    listed = sources.commit_pulls(repository, commit)
    if listed:
        return listed[0]
    if merges:
        return merges[-1][0]
    return None
