"""`curator deliver`: shadow delivery of built challenges as one pull request (docs/curator.md section 13).

The challenges builds wrote into a fixture tree are listed oldest first. One already delivered to the base branch, or
carried by an open curator pull request, is skipped, and one whose key the base holds with another bundle is blocked
with `case_exists`, because the curator adds to the catalogue and never edits it. Editorial flags and templated slots
block nothing: the pull request body lists them first for the owner. The policy's number of challenges goes onto a new
branch from the base, one commit each, placed as `write` places them outside every track the base holds, with the stats
file's journey lists rewritten and the link-preview cards rendered. The branch may change no existing file besides the
journey list and the stats file, and `touches_catalogue` stops it otherwise. LiCode's own checks and the tests that
read fixtures then run on that checkout, and a failure discards the branch before anything is pushed. Otherwise the
branch is pushed and one pull request is opened, which the owner merges or closes. The local worktree and branch are
removed either way. Nothing here merges."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path, PurePosixPath

from curator.domain.contracts import Bundle
from curator.domain.policy import DeliveryPolicy
from curator.domain.profile import Profile
from curator.domain.review_body import review_body
from curator.domain.runs import CandidateRecord
from curator.services.ports import AppChecks, DeliveryRepository, PullRequests
from curator.services.validate import first_failure
from curator.services.write import case_folder, journey_stats, place, published_tracks



@dataclass(frozen=True)
class Layout:
    """Where the checkout keeps its fixture tree and its stats file, as its case contract names them."""

    fixtures: PurePosixPath
    stats: PurePosixPath

    def editable(self) -> frozenset[str]:
        """The existing files a delivery may change: the journey list and the stats file."""
        return frozenset({str(self.fixtures / "journeys.yaml"), str(self.stats)})


@dataclass(frozen=True)
class Candidate:
    """A built challenge to deliver, which the base does not hold."""

    key: str
    folder: Path
    bundle: Bundle
    profile: Profile

    def paths(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(excerpt.path for excerpt in self.bundle.excerpts if excerpt.kind == "change"))


@dataclass
class Delivery:
    """Each challenge considered, with what became of it, and the pull request opened or the reason none was."""

    candidates: list[CandidateRecord] = field(default_factory=list)
    stopped: str | None = None
    url: str | None = None

    @property
    def failed(self) -> bool:
        return self.stopped is not None

    def note(self, key: str, outcome: str, reason: str) -> None:
        self.candidates.append(CandidateRecord(function=None, subject=key, outcome=outcome, reason=reason))

    def lines(self) -> list[str]:
        if not self.candidates:
            return ["nothing new to deliver"]
        lines = [f"{candidate.subject}\tblocked: {candidate.reason}" for candidate in self.candidates if candidate.outcome == "blocked"]
        lines += [f"{candidate.subject}\tleft for the next delivery" for candidate in self.candidates if candidate.outcome == "waiting"]
        if self.url is None and self.stopped is None:
            return lines
        if self.stopped is not None:
            return [*lines, f"stopped before the push: {self.stopped}"]
        lines += [f"{candidate.subject}\tdelivered" for candidate in self.candidates if candidate.outcome == "delivered"]
        return [*lines, f"opened {self.url}"]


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


def candidates(tree: Path, repository: DeliveryRepository, carried: frozenset[str], profiles: dict[str, Profile], layout: Layout, delivery: Delivery) -> list[Candidate]:
    """The built challenges the base does not hold. A case an open curator pull request carries waits for that pull
    request, one the base holds with the same bundle was delivered already, and one it holds with another bundle is
    blocked, since the catalogue on the base is never edited."""
    base = repository.base_cases()
    found = []
    for _, key in built_keys(tree):
        if key in carried:
            continue
        folder = case_folder(tree, key)
        data = (folder / "evidence" / "bundle.json").read_bytes()
        if key in base:
            if repository.base_file(str(layout.fixtures / "cases" / key / "evidence" / "bundle.json")) != data:
                delivery.note(key, "blocked", "case_exists: the base already holds this case, and the curator never edits it")
            continue
        bundle = Bundle.model_validate_json(data)
        found.append(Candidate(key=key, folder=folder, bundle=bundle, profile=profile_of(bundle, profiles)))
    return found


def commit_message(candidate: Candidate) -> str:
    return f"Add the curated case {candidate.key}"


def title(chosen: list[Candidate]) -> str:
    if len(chosen) == 1:
        return f"Curated challenge for review: {chosen[0].key}"
    return f"Curated challenges for review: {chosen[0].key} and {len(chosen) - 1} more"


def lay(root: Path, candidate: Candidate, layout: Layout, closed: frozenset[str]) -> None:
    """Copy one challenge into the checkout's fixtures, place it in a track the base does not hold, and list it in the
    stats file."""
    fixtures = root / layout.fixtures
    shutil.copytree(candidate.folder, case_folder(fixtures, candidate.key))
    place(fixtures, candidate.profile, (candidate.key,), candidate.paths(), closed)
    journey_stats(fixtures, root / layout.stats)


def deliver(tree: Path, repository: DeliveryRepository, pulls: PullRequests, checks: AppChecks, policy: DeliveryPolicy, profiles: dict[str, Profile], layout: Layout, today: date) -> Delivery:
    delivery = Delivery()
    waiting = candidates(tree, repository, pulls.open_cases(), profiles, layout, delivery)
    if not waiting:
        return delivery
    chosen, left = waiting[: policy.challenges], waiting[policy.challenges :]
    for candidate in left:
        delivery.note(candidate.key, "waiting", "left for the next delivery")
    branch = f"curator/{today.isoformat()}-{chosen[0].key}"
    root = repository.branch(branch)
    try:
        opened(delivery, root, branch, chosen, repository, pulls, checks, layout)
    finally:
        repository.discard(root, branch)
    return delivery


def stop(delivery: Delivery, chosen: list[Candidate], reason: str) -> None:
    delivery.stopped = reason
    for candidate in chosen:
        delivery.note(candidate.key, "stopped", reason)


def opened(delivery: Delivery, root: Path, branch: str, chosen: list[Candidate], repository: DeliveryRepository, pulls: PullRequests, checks: AppChecks, layout: Layout) -> None:
    """Commit each challenge with its cards, check that no existing file but the editable ones changed, check the
    checkout, then push and open the pull request when every check passes."""
    closed = published_tracks(root / layout.fixtures)
    for candidate in chosen:
        lay(root, candidate, layout, closed)
        rendered = checks.render_cards(root)
        if not rendered.passed:
            stop(delivery, chosen, f"the cards did not render: {rendered.detail}")
            return
        repository.commit(root, commit_message(candidate))
    touched = sorted(set(repository.modified(root)) - layout.editable())
    if touched:
        stop(delivery, chosen, f"touches_catalogue: the branch changes {', '.join(touched)}")
        return
    stopped = first_failure(checks.check(root, chosen[0].profile))
    if stopped is not None:
        stop(delivery, chosen, f"{stopped.reason}: {stopped.detail}")
        return
    repository.push(root, branch)
    delivery.url = pulls.open(branch, title(chosen), review_body(tuple(candidate.bundle for candidate in chosen)))
    for candidate in chosen:
        delivery.note(candidate.key, "delivered", delivery.url)
