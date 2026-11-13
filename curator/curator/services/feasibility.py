"""Feasibility probe P4: for discovered fixes with tests, does the harness reach a target? Each fix is fetched, probes
are proposed from its test diff, and they run at the fix's base and head. The answer is counts and reasons only: no
rule changes in response to a single failure."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from curator.domain.contracts import Observation, Seed
from curator.domain.outcome import Abstain
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.services.assemble import pull_revisions
from curator.services.observe import PackageFiles, classify, deciding, observe, propose_probes
from curator.services.ports import GitObjects, Sandbox, SourceReader


REACHED = "reached"


@dataclass(frozen=True)
class Reach:
    seed: Seed
    outcome: str
    probes: int
    discriminating: int
    detail: str


def head_outcomes(observations: tuple[Observation, ...], head: str) -> Counter[str]:
    return Counter(observation.outcome for observation in observations if observation.revision == head)


def reach(seed: Seed, sources: SourceReader, git: GitObjects, sandbox: Sandbox, profile: Profile, policy: Policy) -> Reach:
    """Whether at least one probe from the fix's own tests decides at its head: a value, or an exception that is not
    a signature error."""
    found = sources.pull(profile.repository, seed.pull)
    if found.pull is None:
        return Reach(seed=seed, outcome="source_gap", probes=0, discriminating=0, detail=f"the pull request is {found.status}")
    revisions = pull_revisions(git, found.pull)
    if isinstance(revisions, Abstain):
        return Reach(seed=seed, outcome=revisions.reason, probes=0, discriminating=0, detail=revisions.detail)
    probes = propose_probes(found.pull, revisions.base, revisions.head, git, profile, policy)
    if not probes:
        return Reach(seed=seed, outcome="no_probe", probes=0, discriminating=0, detail="no assert in the changed tests calls a changed function with literals")
    observations = observe(probes, (revisions.base, revisions.head), sandbox, PackageFiles(git=git, roots=profile.package_roots))
    classified = classify(probes, observations, revisions.base, revisions.head)
    if any(deciding(observation) for observation in observations if observation.revision == revisions.head):
        return Reach(seed=seed, outcome=REACHED, probes=len(probes), discriminating=len(classified.discriminating), detail="")
    outcomes = head_outcomes(observations, revisions.head)
    return Reach(seed=seed, outcome="unharnessable", probes=len(probes), discriminating=0, detail=", ".join(f"{name} {count}" for name, count in sorted(outcomes.items())))


def summary_lines(results: list[Reach]) -> list[str]:
    total = len(results)
    reached = sum(1 for result in results if result.outcome == REACHED)
    discriminating = sum(1 for result in results if result.discriminating > 0)
    lines = [f"fixes {total}, reached {reached}, with a discriminating probe {discriminating}"]
    for outcome, count in Counter(result.outcome for result in results).most_common():
        lines.append(f"  {outcome}: {count}")
    return lines
