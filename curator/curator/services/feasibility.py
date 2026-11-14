"""Feasibility probe P4: for discovered fixes with tests, does either sandbox tier reach a target? Each fix is fetched,
the harness tries probes proposed from its test diff at the fix's base and head, and when that gives no discriminating
probe and the second tier runs, the fix's own tests are run there. The answer is counts and reasons only: no rule
changes in response to a single failure."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from curator.domain.contracts import Observation, PullSnapshot, Seed
from curator.domain.dependencies import Unresolved
from curator.domain.observed import deciding
from curator.domain.outcome import Abstain
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.services.assemble import Revisions, pull_revisions
from curator.services.observe import PackageFiles, classify, observe, propose_probes
from curator.services.ports import GitObjects, Sandbox, SourceReader
from curator.services.tests_tier import SecondTier, propose_tests


REACHED = "reached"
HARNESS = "harness"
TESTS = "tests"


@dataclass(frozen=True)
class Reach:
    seed: Seed
    tier: str
    outcome: str
    probes: int
    discriminating: int
    detail: str


def head_outcomes(observations: tuple[Observation, ...], head: str) -> Counter[str]:
    return Counter(observation.outcome for observation in observations if observation.revision == head)


def outcome_counts(observations: tuple[Observation, ...], head: str) -> str:
    return ", ".join(f"{name} {count}" for name, count in sorted(head_outcomes(observations, head).items()))


def harness_reach(seed: Seed, pull: PullSnapshot, revisions: Revisions, git: GitObjects, sandbox: Sandbox, profile: Profile, policy: Policy) -> Reach:
    """Whether at least one probe from the fix's own tests decides at its head: a value, or an exception that is not
    a signature error."""
    probes = propose_probes(pull, revisions.base, revisions.head, git, profile, policy)
    if not probes:
        return Reach(seed=seed, tier=HARNESS, outcome="no_probe", probes=0, discriminating=0, detail="no assert in the changed tests calls a changed function with literals")
    observations = observe(probes, (revisions.base, revisions.head), sandbox, PackageFiles(git=git, roots=profile.package_roots))
    classified = classify(probes, observations, revisions.base, revisions.head)
    if any(deciding(observation) for observation in observations if observation.revision == revisions.head):
        return Reach(seed=seed, tier=HARNESS, outcome=REACHED, probes=len(probes), discriminating=len(classified.discriminating), detail="")
    return Reach(seed=seed, tier=HARNESS, outcome="unharnessable", probes=len(probes), discriminating=0, detail=outcome_counts(observations, revisions.head))


def tests_reach(seed: Seed, pull: PullSnapshot, revisions: Revisions, git: GitObjects, tier: SecondTier, profile: Profile, policy: Policy) -> Reach:
    """Whether at least one test the fix added or changed decides at its head, run with its own environment."""
    probes = propose_tests(pull, revisions.base, revisions.head, git, profile, policy)
    if not probes:
        return Reach(seed=seed, tier=TESTS, outcome="no_test", probes=0, discriminating=0, detail="the fix adds or changes no test function")
    for revision in (revisions.base, revisions.head):
        lock = tier.lock_at(revision)
        if isinstance(lock, Unresolved):
            return Reach(seed=seed, tier=TESTS, outcome="environment_unresolved", probes=len(probes), discriminating=0, detail=lock.detail[:200])
    observations = tier.observe(probes, (revisions.base, revisions.head))
    classified = classify(probes, observations, revisions.base, revisions.head)
    if any(deciding(observation) for observation in observations if observation.revision == revisions.head):
        return Reach(seed=seed, tier=TESTS, outcome=REACHED, probes=len(probes), discriminating=len(classified.discriminating), detail="")
    return Reach(seed=seed, tier=TESTS, outcome="unrunnable", probes=len(probes), discriminating=0, detail=outcome_counts(observations, revisions.head))


def reach(seed: Seed, sources: SourceReader, git: GitObjects, sandbox: Sandbox, tier: SecondTier | None, profile: Profile, policy: Policy) -> Reach:
    """The first tier's answer, or the second's when the first gives no discriminating probe and the second runs."""
    found = sources.pull(profile.repository, seed.pull)
    if found.pull is None:
        return Reach(seed=seed, tier=HARNESS, outcome="source_gap", probes=0, discriminating=0, detail=f"the pull request is {found.status}")
    revisions = pull_revisions(git, found.pull)
    if isinstance(revisions, Abstain):
        return Reach(seed=seed, tier=HARNESS, outcome=revisions.reason, probes=0, discriminating=0, detail=revisions.detail)
    first = harness_reach(seed, found.pull, revisions, git, sandbox, profile, policy)
    if first.discriminating > 0 or tier is None:
        return first
    return tests_reach(seed, found.pull, revisions, git, tier, profile, policy)


def summary_lines(results: list[Reach]) -> list[str]:
    total = len(results)
    reached = sum(1 for result in results if result.outcome == REACHED)
    discriminating = sum(1 for result in results if result.discriminating > 0)
    lines = [f"fixes {total}, reached {reached}, with a discriminating probe {discriminating}"]
    for (tier, outcome), count in Counter((result.tier, result.outcome) for result in results).most_common():
        lines.append(f"  {tier} {outcome}: {count}")
    return lines
