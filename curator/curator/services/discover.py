"""Seeds: merged pull requests in a profile's window that look like corrections and change both package code and
tests.

Discovery runs in this order. It resolves the repository's current name, because search refuses a former one. It
lists the bug-labelled issues closed in the window and the pull requests merged in it, each by search split by date.
It ranks the pull requests by what the search results alone show, then checks them in that order: a linked issue's
title when nothing else speaks of a correction, then the changed files. A check costs one or two core requests, so
the meter decides how many candidates are checked. When it runs out, or GitHub asks for a longer wait than the
reader may spend, discovery returns the seeds found so far, which are already in `seeds.jsonl`. A search GitHub
refuses or defers raises `DiscoveryStopped`, so an empty result always means nothing matched.

Priority, highest first:

    4  closes an issue carrying one of the profile's bug labels, or carries one itself
    3  its title speaks of a regression
    2  its title speaks of a fix, a bug or a breakage
    1  only its body or a linked issue does

plus 1 / (1 + the number of changed files under a package root), so a smaller change ranks first within a class.
Ties go to the later merge, then the higher number."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError

from curator.adapters.github_payloads import ApiFile, ApiIssue, ApiSearchItem
from curator.adapters.github_rest import API, FILE_CAP, Collected, GitHubRest
from curator.adapters.store import append_line, read_lines
from curator.domain.availability import closing_numbers
from curator.domain.budget import Meter
from curator.domain.contracts import Seed, short_id
from curator.domain.profile import Profile
from curator.services.ports import BudgetPaused


REGRESSION = re.compile(r"\bregress(?:ion|ions|ed|es)?\b", re.IGNORECASE)
CORRECTION = re.compile(
    r"\b(?:(?:bug|hot)?fix(?:e[sd]|ing)?|bugs?|buggy|regress(?:ion|ions|ed|es)?|break(?:s|age|ing)?|broke(?:n)?)\b",
    re.IGNORECASE,
)


class SeedStore(Protocol):
    root: Path


class DiscoveryStopped(RuntimeError):
    """GitHub did not answer a request discovery needs: a wait it asked for ends at `retry_at`, or it refused."""

    def __init__(self, message: str, retry_at: datetime | None) -> None:
        super().__init__(message)
        self.retry_at = retry_at


@dataclass(frozen=True)
class Candidate:
    item: ApiSearchItem
    merged_at: datetime
    closes: tuple[int, ...]
    score: int


def under(path: str, roots: tuple[str, ...]) -> bool:
    return any(path == root or path.startswith(f"{root.rstrip('/')}/") for root in roots)


def label_query(labels: tuple[str, ...]) -> str:
    return ",".join(f'"{label}"' for label in labels)


def text_score(title: str, body: str | None) -> int:
    if REGRESSION.search(title):
        return 3
    if CORRECTION.search(title):
        return 2
    if body is not None and CORRECTION.search(body):
        return 1
    return 0


def candidate(item: ApiSearchItem, bug_issues: frozenset[int], profile: Profile, repositories: tuple[str, ...]) -> Candidate | None:
    """A merged pull request ranked by its search result alone, or None when nothing could make it a correction."""
    if item.pull_request is None or item.pull_request.merged_at is None:
        return None
    closes = closing_numbers(item.body or "", repositories)
    labelled = any(label.name in profile.bug_labels for label in item.labels)
    score = text_score(item.title, item.body)
    if labelled or bug_issues.intersection(closes):
        score = 4
    if score == 0 and not closes:
        return None
    return Candidate(item=item, merged_at=item.pull_request.merged_at, closes=closes, score=score)


def ranked(candidates: list[Candidate]) -> list[Candidate]:
    return sorted(candidates, key=lambda found: (-found.score, -found.merged_at.timestamp(), -found.item.number))


def seed_id(profile: Profile, number: int) -> str:
    return short_id("seed", profile.key, str(number))


def recorded_seeds(store: SeedStore) -> set[str]:
    return {Seed.model_validate_json(line).id for line in read_lines(store.root / "seeds.jsonl")}


@dataclass
class Discovery:
    profile: Profile
    meter: Meter
    rest: GitHubRest
    repository: str

    def search(self, base: str, qualifier: str, since: date, until: date) -> Collected:
        found = self.rest.search_dated(base, qualifier, since, until, self.meter)
        if found.status != "ok":
            raise DiscoveryStopped(found.detail, found.retry_at)
        return found

    def bug_issues(self, since: date, until: date) -> frozenset[int]:
        if not self.profile.bug_labels:
            return frozenset()
        base = f"repo:{self.repository} is:issue label:{label_query(self.profile.bug_labels)}"
        found = self.search(base, "closed", since, until)
        return frozenset(ApiSearchItem.model_validate(item.value).number for item in found.items)

    def merged(self, since: date, until: date) -> tuple[ApiSearchItem, ...]:
        found = self.search(f"repo:{self.repository} is:pr is:merged", "merged", since, until)
        return tuple(ApiSearchItem.model_validate(item.value) for item in found.items)

    def linked_issue_speaks(self, numbers: tuple[int, ...]) -> bool:
        for number in numbers:
            found = self.rest.get(f"{API}/repos/{self.repository}/issues/{number}", self.meter)
            if found.status == "retry_at":
                raise DiscoveryStopped(found.detail, found.retry_at)
            if found.status != "ok" or found.item is None:
                continue
            try:
                issue = ApiIssue.model_validate(found.item.value)
            except ValidationError:
                continue
            if CORRECTION.search(issue.title) or any(label.name in self.profile.bug_labels for label in issue.labels):
                return True
        return False

    def package_files(self, number: int) -> int | None:
        """The changed files under a package root, or None when the change touches no package or no test file."""
        found = self.rest.collection(f"{API}/repos/{self.repository}/pulls/{number}/files", FILE_CAP, self.meter)
        if found.status == "retry_at":
            raise DiscoveryStopped(found.detail, found.retry_at)
        if found.status != "ok":
            return None
        paths = [ApiFile.model_validate(item.value).filename for item in found.items]
        package = [path for path in paths if under(path, self.profile.package_roots)]
        if not package or not any(under(path, self.profile.test_roots) for path in paths):
            return None
        return len(package)

    def check(self, found: Candidate) -> Seed | None:
        score = found.score
        if score == 0:
            if not self.linked_issue_speaks(found.closes):
                return None
            score = 1
        package = self.package_files(found.item.number)
        if package is None:
            return None
        return Seed(
            id=seed_id(self.profile, found.item.number),
            profile=self.profile.key,
            pull=found.item.number,
            title=found.item.title,
            merged_at=found.merged_at,
            priority=round(score + 1 / (1 + package), 6),
            state="new",
            reason=None,
        )


def current_name(profile: Profile, meter: Meter, rest: GitHubRest) -> str:
    found = rest.get(f"{API}/repos/{profile.repository}", meter)
    if found.status == "retry_at":
        raise DiscoveryStopped(found.detail, found.retry_at)
    if found.status != "ok" or found.item is None or not isinstance(found.item.value, dict):
        return profile.repository
    name = found.item.value.get("full_name")
    if not isinstance(name, str):
        return profile.repository
    return name


def check_in_order(discovery: Discovery, candidates: list[Candidate], store: SeedStore) -> list[Seed]:
    """Check candidates in rank order until the meter or GitHub stops it, journalling each new seed at once."""
    known = recorded_seeds(store)
    seeds: list[Seed] = []
    for found in candidates:
        try:
            seed = discovery.check(found)
        except (BudgetPaused, DiscoveryStopped):
            break
        if seed is None:
            continue
        seeds.append(seed)
        if seed.id not in known:
            append_line(store.root / "seeds.jsonl", seed.model_dump_json())
            known.add(seed.id)
    return seeds


def discover(profile: Profile, since: date, meter: Meter, rest: GitHubRest, store: SeedStore) -> list[Seed]:
    """Seeds of one profile merged from `since`, or from the profile's window when that starts later, through the
    reader's today. Returned in priority order and appended to the store's `seeds.jsonl` unless already there."""
    start = max(since, profile.window.since)
    until = rest.clock().date()
    repository = current_name(profile, meter, rest)
    discovery = Discovery(profile=profile, meter=meter, rest=rest, repository=repository)
    repositories = (repository, profile.repository, *profile.previous_names)
    bug_issues = discovery.bug_issues(start, until)
    candidates = [found for found in (candidate(item, bug_issues, profile, repositories) for item in discovery.merged(start, until)) if found is not None]
    seeds = check_in_order(discovery, ranked(candidates), store)
    return sorted(seeds, key=lambda seed: (-seed.priority, -seed.merged_at.timestamp(), -seed.pull))
