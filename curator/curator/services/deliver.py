"""`curator deliver`: shadow delivery of built challenges as one pull request (docs/curator.md section 13).

The challenges builds wrote into a fixture tree are listed oldest first, and any already on the base branch or in an
open curator pull request is skipped. The policy's number of them goes onto a new branch from the base, one commit
each, placed into their tracks as `write` places them, with the stats file's journey lists rewritten and the link-preview
cards rendered. LiCode's own checks and the tests that read fixtures then run on that checkout, and a failure discards
the branch before anything is pushed. Otherwise the branch is pushed and one pull request is opened, which
the owner merges, edits or closes. The local worktree and branch are removed either way. Nothing here merges."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path, PurePosixPath

from curator.domain.contracts import Bundle
from curator.domain.policy import DeliveryPolicy
from curator.domain.profile import Profile
from curator.domain.review_body import review_body
from curator.services.ports import AppChecks, DeliveryRepository, PullRequests
from curator.services.validate import first_failure
from curator.services.write import case_folder, journey_stats, place



@dataclass(frozen=True)
class Layout:
    """Where the checkout keeps its fixture tree and its stats file, as its case contract names them."""

    fixtures: PurePosixPath
    stats: PurePosixPath


@dataclass(frozen=True)
class Candidate:
    """A built challenge to deliver. `update` marks one whose case the base already holds with a different bundle,
    which a rebuild replaces whole."""

    key: str
    folder: Path
    bundle: Bundle
    profile: Profile
    update: bool

    def paths(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(excerpt.path for excerpt in self.bundle.excerpts if excerpt.kind == "change"))


@dataclass
class Delivery:
    lines: list[str] = field(default_factory=list)
    url: str | None = None
    failed: bool = False


def built_keys(tree: Path) -> list[tuple[float, str]]:
    """Each case in the tree that a build wrote, with the time its bundle was written."""
    found = [(bundle.stat().st_mtime, bundle.parent.parent.name) for bundle in (tree / "cases").glob("*/evidence/bundle.json")]
    return sorted(found)


def profile_of(bundle: Bundle, profiles: dict[str, Profile]) -> Profile:
    repositories = {version.repository for version in bundle.versions if version.kind == "pull"}
    assert len(repositories) == 1, f"the bundle of {bundle.case} names pull requests from {sorted(repositories)}"
    repository = repositories.pop()
    assert repository in profiles, f"no profile covers {repository}, which {bundle.case} comes from"
    return profiles[repository]


def candidates(tree: Path, repository: DeliveryRepository, carried: frozenset[str], profiles: dict[str, Profile], layout: Layout) -> list[Candidate]:
    """The built challenges not yet delivered: new ones, and ones the base holds whose rebuilt bundle differs. A case
    an open curator pull request carries waits for that pull request."""
    base = repository.base_cases()
    found = []
    for _, key in built_keys(tree):
        if key in carried:
            continue
        folder = case_folder(tree, key)
        data = (folder / "evidence" / "bundle.json").read_bytes()
        update = key in base
        if update and repository.base_file(str(layout.fixtures / "cases" / key / "evidence" / "bundle.json")) == data:
            continue
        bundle = Bundle.model_validate_json(data)
        found.append(Candidate(key=key, folder=folder, bundle=bundle, profile=profile_of(bundle, profiles), update=update))
    return found


def commit_message(candidate: Candidate) -> str:
    if candidate.update:
        return f"Update the curated case {candidate.key}"
    return f"Add the curated case {candidate.key}"


def title(chosen: list[Candidate]) -> str:
    if len(chosen) == 1:
        return f"Curated challenge for review: {chosen[0].key}"
    return f"Curated challenges for review: {chosen[0].key} and {len(chosen) - 1} more"


def lay(root: Path, candidate: Candidate, layout: Layout) -> None:
    """Copy one challenge into the checkout's fixtures, replacing the case it updates, place it in its track, and list
    it in the stats file."""
    fixtures = root / layout.fixtures
    target = case_folder(fixtures, candidate.key)
    if candidate.update:
        shutil.rmtree(target)
    shutil.copytree(candidate.folder, target)
    place(fixtures, candidate.profile, (candidate.key,), candidate.paths())
    journey_stats(fixtures, root / layout.stats)


def deliver(tree: Path, repository: DeliveryRepository, pulls: PullRequests, checks: AppChecks, policy: DeliveryPolicy, profiles: dict[str, Profile], layout: Layout, today: date) -> Delivery:
    delivery = Delivery()
    waiting = candidates(tree, repository, pulls.open_cases(), profiles, layout)
    if not waiting:
        delivery.lines.append("nothing new to deliver")
        return delivery
    chosen, left = waiting[: policy.challenges], waiting[policy.challenges :]
    delivery.lines.extend(f"{candidate.key}\tleft for the next delivery" for candidate in left)
    branch = f"curator/{today.isoformat()}-{chosen[0].key}"
    root = repository.branch(branch)
    try:
        opened(delivery, root, branch, chosen, repository, pulls, checks, layout)
    finally:
        repository.discard(root, branch)
    return delivery


def opened(delivery: Delivery, root: Path, branch: str, chosen: list[Candidate], repository: DeliveryRepository, pulls: PullRequests, checks: AppChecks, layout: Layout) -> None:
    """Commit each challenge with its cards, check the checkout, then push and open the pull request when the checks
    pass."""
    for candidate in chosen:
        lay(root, candidate, layout)
        rendered = checks.render_cards(root)
        if not rendered.passed:
            delivery.lines.append(f"stopped before the push: the cards did not render: {rendered.detail}")
            delivery.failed = True
            return
        repository.commit(root, commit_message(candidate))
    stopped = first_failure(checks.check(root, chosen[0].profile))
    if stopped is not None:
        delivery.lines.append(f"stopped before the push: {stopped.reason}: {stopped.detail}")
        delivery.failed = True
        return
    repository.push(root, branch)
    delivery.url = pulls.open(branch, title(chosen), review_body(tuple(candidate.bundle for candidate in chosen)))
    delivery.lines.extend(f"{candidate.key}\tdelivered" for candidate in chosen)
    delivery.lines.append(f"opened {delivery.url}")
