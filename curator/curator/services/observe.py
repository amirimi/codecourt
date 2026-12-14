"""The evidence builders of F1 and F2 (docs/curator.md section 7): propose probes from the fix's tests, observe them
at pinned revisions in the sandbox, tell discriminating probes from controls, and attribute the behaviour to the
commit that began it and the pull request that commit belongs to."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from curator.domain.budget import Meter
from curator.domain.contracts import Observation, Probe, short_id
from curator.domain.observed import deciding, same_value, target_path
from curator.services.ports import CommitInfo, GitObjects, ProbeRun, Sandbox, SourceReader


MERGE_MESSAGE = re.compile(r"^Merge pull request #(\d+)")


def decoded(data: bytes | None) -> str | None:
    if data is None:
        return None
    return data.decode("utf-8", errors="replace")


def under(path: str, roots: tuple[str, ...]) -> bool:
    """Whether the path sits in one of the roots, where the root `.` holds the whole repository."""
    return any(root == "." or path == root or path.startswith(f"{root.rstrip('/')}/") for root in roots)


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
        started = self.meter.stopwatch()
        found = self.inner.observe(run)
        self.meter.charge_sandbox(self.meter.stopwatch() - started)
        return found


def probe_id(target: str, args: tuple[object, ...], read: str) -> str:
    return short_id("pr", target, json.dumps(list(args), sort_keys=True), read)


def observe(probes: tuple[Probe, ...], revisions: tuple[str, ...], sandbox: Sandbox, files: PackageFiles) -> tuple[Observation, ...]:
    """Every probe at every revision, one batch per revision."""
    targets = tuple(sorted({target_path(probe) for probe in probes}))
    found: list[Observation] = []
    for revision in revisions:
        found.extend(sandbox.observe(ProbeRun(revision=revision, files=files.files(revision, targets), probes=probes)))
    return tuple(found)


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
