"""`curator deliver`: shadow delivery of built challenges as one pull request (docs/curator.md section 13).

The challenges builds wrote into a fixture tree are listed oldest first. One already delivered to the base branch, or
carried by an open curator pull request, is skipped, and one whose key the base holds with another bundle is blocked
with `case_exists`, because the curator adds to the catalogue and never edits it. Editorial flags and templated slots
block nothing: the pull request body lists them first for the owner. The policy's number of challenges goes onto a new
branch from the base, one commit each, placed as `write` places them outside every track the base holds, with the stats
file's journey lists rewritten and the link-preview cards rendered. A new track's words are written from the cases it
holds, once every chosen one has joined it, and stand only when `journey_copy.problems` finds nothing. The branch may change no existing file besides the
journey list and the stats file, and `touches_catalogue` stops it otherwise. CodeCourt's own checks and the tests that
read fixtures then run on that checkout, and a failure discards the branch before anything is pushed. Otherwise the
branch is pushed and one pull request is opened, which the owner merges or closes. The local worktree and branch are
removed either way. Nothing here merges."""

from __future__ import annotations

import shutil

import yaml
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path, PurePosixPath

from curator.domain.contracts import Bundle
from curator.domain.policy import DeliveryPolicy
from curator.domain.profile import Profile
from curator.domain.review_body import review_body
from curator.domain.runs import CandidateRecord
from curator.domain.journey_copy import JourneyDraft, Member, problems, questions
from curator.domain.search_copy import SearchLimits, with_entries
from curator.services.ports import AppChecks, Copywriter, CopyRefused, DeliveryRepository, PullRequests
from curator.services.validate import first_failure
from curator.services.write import case_folder, closed_tracks, describe_track, journey_stats, members, place, published_journeys, published_tracks, track_cases


@dataclass(frozen=True)
class Layout:
    """Where the checkout keeps its fixture tree, its stats file and its search copy, as its case contract names them."""

    fixtures: PurePosixPath
    stats: PurePosixPath
    search_copy: PurePosixPath
    search_limits: SearchLimits

    def editable(self) -> frozenset[str]:
        """The existing files a delivery may change: the journey list, the stats file and the search copy."""
        return frozenset({str(self.fixtures / "journeys.yaml"), str(self.stats), str(self.search_copy)})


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


def lay(root: Path, candidate: Candidate, layout: Layout, closed: frozenset[str]) -> str:
    """Copy one challenge into the checkout's fixtures, place it in a track the base does not hold, list it in the
    stats file, and return the track."""
    fixtures = root / layout.fixtures
    shutil.copytree(candidate.folder, case_folder(fixtures, candidate.key))
    track = place(fixtures, candidate.profile, (candidate.key,), candidate.paths(), closed)
    journey_stats(fixtures, root / layout.stats)
    return track


def journey_material(held: tuple[Member, ...]) -> str:
    """Every case of a journey as a visitor reads it before a call. What a case holds back never reaches the writer."""
    return "\n\n".join(f"case {index} of {len(held)}\n{each.public}" for index, each in enumerate(held, start=1))


def case_material(fixtures: Path, candidate: Candidate) -> str:
    return f"repository: {candidate.profile.repository}\n{(case_folder(fixtures, candidate.key) / 'case.yaml').read_text()}"


def add_case_copy(root: Path, layout: Layout, candidate: Candidate, copywriter: Copywriter, today: date) -> None:
    """Draft the search copy of one case and add it to the copy file."""
    path = root / layout.search_copy
    text = path.read_text()
    path.write_text(with_entries(text, {}, {candidate.key: copywriter.case(case_material(root / layout.fixtures, candidate))}, today))


def add_journey_copy(root: Path, layout: Layout, tracks: dict[str, Profile], copywriter: Copywriter, today: date) -> list[str]:
    """Write each new track's words and search copy, from the track as every chosen case left it, and return what the
    owner should judge about them."""
    path = root / layout.search_copy
    fixtures = root / layout.fixtures
    text = path.read_text()
    written: dict[str, JourneyDraft] = {}
    asked: list[str] = []
    waiting = frozenset(tracks)
    for track, profile in tracks.items():
        held = members(fixtures, profile, tuple(track_cases(fixtures, track) or ()))
        published = published_journeys(fixtures, (published_tracks(fixtures) - waiting) | frozenset(written))
        draft = copywriter.journey(journey_material(held), lambda found: problems(found, held, published, layout.search_limits))
        describe_track(fixtures, profile, track, draft)
        written[track] = draft
        asked += [f"`{track}`: {question}" for question in questions(draft, held)]
    path.write_text(with_entries(text, {track: draft.search for track, draft in written.items()}, {}, today))
    return asked


def deliver(tree: Path, repository: DeliveryRepository, pulls: PullRequests, checks: AppChecks, copywriter: Copywriter, policy: DeliveryPolicy, profiles: dict[str, Profile], layout: Layout, today: date) -> Delivery:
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
        opened(delivery, root, branch, chosen, Sending(repository=repository, pulls=pulls, checks=checks, copywriter=copywriter), layout, today)
    finally:
        repository.discard(root, branch)
    return delivery


def stop(delivery: Delivery, chosen: list[Candidate], reason: str) -> None:
    delivery.stopped = reason
    for candidate in chosen:
        delivery.note(candidate.key, "stopped", reason)


@dataclass(frozen=True)
class Sending:
    """What a delivery acts through: the checkout's branches, the pull requests, CodeCourt's checks and the copywriter."""

    repository: DeliveryRepository
    pulls: PullRequests
    checks: AppChecks
    copywriter: Copywriter


def opened(delivery: Delivery, root: Path, branch: str, chosen: list[Candidate], sending: Sending, layout: Layout, today: date) -> None:
    """Commit each challenge with its cards and search copy, check that no existing file but the editable ones changed,
    check the checkout, then push and open the pull request when every check passes. A new track's words are
    drafted with the last challenge, once every chosen case has joined it, and goes into that commit."""
    closed = closed_tracks(root / layout.fixtures)
    tracks: dict[str, Profile] = {}
    asked: list[str] = []
    for candidate in chosen:
        tracks[lay(root, candidate, layout, closed)] = candidate.profile
        try:
            add_case_copy(root, layout, candidate, sending.copywriter, today)
            if candidate is chosen[-1]:
                asked = add_journey_copy(root, layout, tracks, sending.copywriter, today)
        except CopyRefused as refused:
            stop(delivery, chosen, f"search_copy: {refused}")
            return
        rendered = sending.checks.render_cards(root)
        if not rendered.passed:
            stop(delivery, chosen, f"the cards did not render: {rendered.detail}")
            return
        sending.repository.commit(root, commit_message(candidate))
    touched = sorted(set(sending.repository.modified(root)) - layout.editable())
    if touched:
        stop(delivery, chosen, f"touches_catalogue: the branch changes {', '.join(touched)}")
        return
    stopped = first_failure(sending.checks.check(root, chosen[0].profile))
    if stopped is not None:
        stop(delivery, chosen, f"{stopped.reason}: {stopped.detail}")
        return
    sending.repository.push(root, branch)
    delivery.url = sending.pulls.open(branch, title(chosen), review_body(tuple((candidate.bundle, candidate.profile.packages) for candidate in chosen), tuple(asked)))
    for candidate in chosen:
        delivery.note(candidate.key, "delivered", delivery.url)
