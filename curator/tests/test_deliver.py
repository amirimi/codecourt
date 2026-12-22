"""Shadow delivery: the challenges a build wrote go onto one branch from the base, one commit each, into a track the
base does not hold, and open one pull request only after CodeCourt's checks pass. Nothing new makes no branch, a third
challenge waits, a case already on the base or in an open curator pull request is never sent again, a rebuilt case
the base holds is blocked, and a branch that changes an existing file stops. Flags and templated slots block nothing
and head the body."""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path, PurePosixPath

import yaml

from curator.domain.contracts import Bundle, CaseDraft, EditorialFlag, GateResult
from curator.domain.policy import DeliveryPolicy
from curator.domain.profile import Profile
from curator.adapters.delivery import curator_cases
from curator.adapters.codecourt_contract import Checkout
from curator.domain.review_body import review_body
from curator.domain.journey_copy import JourneyDraft
from curator.domain.search_copy import SearchEntry, SearchLimits
from curator.services.ports import CopyRefused
from curator.services.deliver import Layout, deliver
from curator.services.write import write_case
from tests.acceptance.fixture_tree import HAND_WRITTEN_PAIR, scratch_tree
from tests.acceptance.test_write import episode_cases

TODAY = date(2026, 11, 18)
POLICY = DeliveryPolicy(repository="o/codecourt", base="main", remote="origin", challenges=2)


JOURNEY = JourneyDraft(
    title="When a redirect keeps its credentials",
    destination="Say which redirects carry the Authorization header to the next address.",
    introduction="Requests follows a redirect for you and decides whether to send your credentials again. These changes edit that decision.",
    search_title="When a redirect keeps its credentials: a review",
    search_description="Review Requests changes to redirects and say when the Authorization header is sent again.",
)


@dataclass
class Repository:
    """A base branch without the hand-written pair, each branch a fresh copy of it, and every call recorded."""

    scratch: Path
    codecourt: Checkout
    commits: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)
    pushed: list[str] = field(default_factory=list)
    discarded: list[str] = field(default_factory=list)
    branches: list[str] = field(default_factory=list)

    def base_cases(self) -> frozenset[str]:
        return frozenset(path.name for path in (self.base() / "app" / "fixtures" / "cases").iterdir())

    def base_file(self, path: str) -> bytes | None:
        found = self.base() / path
        if not found.is_file():
            return None
        return found.read_bytes()

    def base(self) -> Path:
        root = self.scratch / "base"
        if not root.is_dir():
            scratch_tree(self.codecourt, root, HAND_WRITTEN_PAIR)
            stats = root / self.codecourt.contract.journey_stats
            stats.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(self.codecourt.root / self.codecourt.contract.journey_stats, stats)
            copy = root / self.codecourt.contract.search_copy
            held = yaml.safe_load((self.codecourt.root / self.codecourt.contract.search_copy).read_text())
            journeys = {key: entry for key, entry in held["journeys"].items() if (root / "app" / "fixtures" / "journeys" / f"{key}.yaml").is_file()}
            cases = {key: entry for key, entry in held["cases"].items() if (root / "app" / "fixtures" / "cases" / key).is_dir()}
            copy.write_text(yaml.safe_dump({"pages": held["pages"], "journeys": journeys, "cases": cases}, sort_keys=False, allow_unicode=True))
        return root

    def branch(self, name: str) -> Path:
        self.branches.append(name)
        root = self.scratch / f"branch-{len(self.branches)}"
        shutil.copytree(self.base(), root)
        return root

    def commit(self, root: Path, message: str) -> None:
        cases = tuple(sorted(path.name for path in (root / "app" / "fixtures" / "cases").iterdir()))
        self.commits.append((message, cases))

    def modified(self, root: Path) -> tuple[str, ...]:
        base = self.base()
        found = []
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(base)
            if not (root / relative).is_file() or (root / relative).read_bytes() != path.read_bytes():
                found.append(str(relative))
        return tuple(found)

    def push(self, root: Path, name: str) -> None:
        self.pushed.append(name)

    def discard(self, root: Path, name: str) -> None:
        self.discarded.append(name)


@dataclass
class Pulls:
    carried: frozenset[str] = frozenset()
    opened: list[tuple[str, str, str]] = field(default_factory=list)

    def open_cases(self) -> frozenset[str]:
        return self.carried

    def open(self, branch: str, title: str, body: str) -> str:
        self.opened.append((branch, title, body))
        return f"https://github.com/o/codecourt/pull/{len(self.opened)}"


PASSING = GateResult(id="L1", passed=True, detail="fixtures load")


@dataclass
class Checks:
    result: GateResult
    roots: list[Path] = field(default_factory=list)
    rendered: list[Path] = field(default_factory=list)
    cards: bool = True
    touches: str | None = None

    def render_cards(self, root: Path) -> GateResult:
        self.rendered.append(root)
        if self.touches is not None:
            (root / self.touches).write_text("rewritten by a delivery\n")
        return GateResult(id="L4", passed=self.cards, detail="node: cannot find module @playwright/test")

    def check(self, root: Path, profile: Profile) -> tuple[GateResult, ...]:
        self.roots.append(root)
        return (self.result,)


@dataclass
class Copywriter:
    """Drafts an entry for every case and the given words for a journey, and records the material it was given."""

    asked: list[tuple[str, str]] = field(default_factory=list)
    refuse: str | None = None
    draft: JourneyDraft = JOURNEY

    def case(self, material: str) -> SearchEntry:
        if self.refuse is not None:
            raise CopyRefused(self.refuse)
        self.asked.append(("case", material))
        number = len(self.asked)
        return SearchEntry(title=f"case title {number}", description=f"The case description {number}.")

    def journey(self, material: str, check: Callable[[JourneyDraft], tuple[str, ...]]) -> JourneyDraft:
        self.asked.append(("journey", material))
        found = check(self.draft)
        if found:
            raise CopyRefused(", and ".join(found))
        return self.draft


def built(codecourt: Checkout, scratch: Path, profile: Profile, count: int) -> tuple[Path, list[str]]:
    """A store's fixture tree holding `count` built challenges, the first written first."""
    tree = scratch_tree(codecourt, scratch / "built", HAND_WRITTEN_PAIR)
    draft, bundle = episode_cases(codecourt, profile)[0]
    keys = []
    for index in range(count):
        key = draft.key
        if index:
            key = f"{draft.key}-{index + 1}"
        folder = write_case(CaseDraft.model_validate({**draft.model_dump(), "key": key}), Bundle.model_validate({**bundle.model_dump(), "case": key}), tree)
        stamp = 1_700_000_000 + index
        os.utime(folder / "evidence" / "bundle.json", (stamp, stamp))
        keys.append(key)
    return tree, keys


def profiles(profile: Profile) -> dict[str, Profile]:
    return {profile.repository: profile}


def layout(codecourt: Checkout) -> Layout:
    return Layout(fixtures=PurePosixPath(codecourt.contract.fixtures), stats=PurePosixPath(codecourt.contract.journey_stats), search_copy=PurePosixPath(codecourt.contract.search_copy), search_limits=SearchLimits(title=60, description=155))


def test_two_built_challenges_go_onto_one_branch_one_commit_each_and_open_one_pull_request(tmp_path, requests_profile, codecourt):
    tree, keys = built(codecourt, tmp_path, requests_profile, 2)
    repository, pulls, checks = Repository(scratch=tmp_path, codecourt=codecourt), Pulls(), Checks(result=PASSING)
    delivery = deliver(tree, repository, pulls, checks, Copywriter(), POLICY, profiles(requests_profile), layout(codecourt), TODAY)
    branch = f"curator/2026-11-18-{keys[0]}"
    assert repository.branches == [branch]
    assert [message for message, _ in repository.commits] == [f"Add the curated case {key}" for key in keys]
    assert keys[0] in repository.commits[0][1] and keys[1] not in repository.commits[0][1]
    assert repository.pushed == [branch]
    assert [opened[0] for opened in pulls.opened] == [branch]
    assert checks.roots == [tmp_path / "branch-1"]
    journeys = tmp_path / "branch-1" / "app" / "fixtures" / "journeys"
    assert yaml.safe_load((journeys / "requests-credentials-2.yaml").read_text())["cases"] == keys
    assert (journeys / "requests-credentials.yaml").read_bytes() == (repository.base() / "app" / "fixtures" / "journeys" / "requests-credentials.yaml").read_bytes()
    assert checks.rendered == [tmp_path / "branch-1", tmp_path / "branch-1"]
    stats = (tmp_path / "branch-1" / "docs" / "journey-stats.sql").read_text()
    assert all(f"('requests-credentials-2', '{key}')" in stats for key in keys)
    assert delivery.url == "https://github.com/o/codecourt/pull/1" and not delivery.failed


def test_a_second_delivery_with_nothing_new_makes_no_branch(tmp_path, requests_profile, codecourt):
    tree, keys = built(codecourt, tmp_path, requests_profile, 1)
    repository = Repository(scratch=tmp_path, codecourt=codecourt)
    delivery = deliver(tree, repository, Pulls(carried=frozenset(keys)), Checks(result=PASSING), Copywriter(), POLICY, profiles(requests_profile), layout(codecourt), TODAY)
    assert repository.branches == []
    assert delivery.lines() == ["nothing new to deliver"]


def test_a_failing_check_stops_before_the_push_and_discards_the_branch(tmp_path, requests_profile, codecourt):
    tree, _ = built(codecourt, tmp_path, requests_profile, 1)
    repository, pulls = Repository(scratch=tmp_path, codecourt=codecourt), Pulls()
    failing = Checks(result=GateResult(id="L1", passed=False, detail="case.yaml: unknown field"))
    delivery = deliver(tree, repository, pulls, failing, Copywriter(), POLICY, profiles(requests_profile), layout(codecourt), TODAY)
    assert repository.pushed == [] and pulls.opened == []
    assert repository.discarded == repository.branches
    assert delivery.failed
    assert "case.yaml: unknown field" in delivery.lines()[-1]


def test_a_third_challenge_waits_for_the_next_delivery_and_is_named(tmp_path, requests_profile, codecourt):
    tree, keys = built(codecourt, tmp_path, requests_profile, 3)
    repository = Repository(scratch=tmp_path, codecourt=codecourt)
    delivery = deliver(tree, repository, Pulls(), Checks(result=PASSING), Copywriter(), POLICY, profiles(requests_profile), layout(codecourt), TODAY)
    assert len(repository.commits) == 2
    assert f"{keys[2]}\tleft for the next delivery" in delivery.lines()


def test_the_body_holds_each_challenge_s_evidence_for_the_owner(requests_profile, codecourt):
    _, bundle = episode_cases(codecourt, requests_profile)[0]
    body = review_body(((bundle, requests_profile.packages),), ())
    assert f"## {bundle.case}" in body
    assert f"- Function: `{bundle.function}`" in body
    assert "- Change: pull request 4718" in body
    assert "- Consequence: pull request 4851" in body
    assert "| Row | Change base | Change head | Consequence base | Consequence head |" in body
    assert f"Gates: {sum(gate.passed for gate in bundle.gates)} of {len(bundle.gates)} passed" in body
    assert "Review answers" in body
    assert body.index("## Review notes") < body.index(f"## {bundle.case}")
    for line in ("- Quality signals:", "- Model cost:"):
        assert line in body
    assert len(body) < 60_000


def test_only_open_curator_pull_requests_carry_cases_and_a_case_is_its_folder_under_the_fixtures():
    listed = [
        {"headRefName": "curator/2026-11-18-a", "files": [{"path": "app/fixtures/cases/a/case.yaml"}, {"path": "app/fixtures/journeys/t.yaml"}]},
        {"headRefName": "feature", "files": [{"path": "app/fixtures/cases/b/case.yaml"}]},
    ]
    assert curator_cases(listed, PurePosixPath("app") / "fixtures" / "cases") == frozenset({"a"})


def test_cards_that_do_not_render_stop_the_delivery_before_any_commit_or_push(tmp_path, requests_profile, codecourt):
    tree, _ = built(codecourt, tmp_path, requests_profile, 1)
    repository, pulls = Repository(scratch=tmp_path, codecourt=codecourt), Pulls()
    delivery = deliver(tree, repository, pulls, Checks(result=PASSING, cards=False), Copywriter(), POLICY, profiles(requests_profile), layout(codecourt), TODAY)
    assert repository.commits == [] and repository.pushed == [] and pulls.opened == []
    assert repository.discarded == repository.branches
    assert delivery.failed and "@playwright/test" in delivery.lines()[-1]


def test_a_case_the_base_holds_is_skipped_when_unchanged_and_blocked_when_rebuilt(tmp_path, requests_profile, codecourt):
    tree, keys = built(codecourt, tmp_path, requests_profile, 1)
    repository = Repository(scratch=tmp_path, codecourt=codecourt)
    held = repository.base() / "app" / "fixtures" / "cases" / keys[0]
    shutil.copytree(tree / "cases" / keys[0], held)
    unchanged = deliver(tree, repository, Pulls(), Checks(result=PASSING), Copywriter(), POLICY, profiles(requests_profile), layout(codecourt), TODAY)
    assert unchanged.lines() == ["nothing new to deliver"]
    (held / "evidence" / "bundle.json").write_text("{}\n")
    rebuilt = deliver(tree, repository, Pulls(), Checks(result=PASSING), Copywriter(), POLICY, profiles(requests_profile), layout(codecourt), TODAY)
    assert repository.branches == [] and repository.commits == []
    assert rebuilt.lines() == [f"{keys[0]}\tblocked: case_exists: the base already holds this case, and the curator never edits it"]


def test_a_branch_that_changes_an_existing_file_stops_before_the_push(tmp_path, requests_profile, codecourt):
    tree, keys = built(codecourt, tmp_path, requests_profile, 1)
    repository, pulls = Repository(scratch=tmp_path, codecourt=codecourt), Pulls()
    existing = "app/fixtures/journeys/requests-credentials.yaml"
    delivery = deliver(tree, repository, pulls, Checks(result=PASSING, touches=existing), Copywriter(), POLICY, profiles(requests_profile), layout(codecourt), TODAY)
    assert repository.pushed == [] and pulls.opened == []
    assert repository.discarded == repository.branches
    assert delivery.lines()[-1] == f"stopped before the push: touches_catalogue: the branch changes {existing}"


def rebundled(tree: Path, key: str, update: dict) -> None:
    path = tree / "cases" / key / "evidence" / "bundle.json"
    stamp = path.stat().st_mtime
    bundle = Bundle.model_validate_json(path.read_bytes())
    path.write_text(bundle.model_copy(update=update).model_dump_json())
    os.utime(path, (stamp, stamp))


def test_flags_and_templated_slots_block_nothing_and_head_the_body(tmp_path, requests_profile, codecourt):
    tree, keys = built(codecourt, tmp_path, requests_profile, 2)
    bundle = Bundle.model_validate_json((tree / "cases" / keys[0] / "evidence" / "bundle.json").read_bytes())
    quality = bundle.quality.model_copy(update={"templated_slots": ("accept.response",)})
    rebundled(tree, keys[0], {"quality": quality, "flags": (EditorialFlag(flag="answer_given_away", text="the port check"),)})
    repository, pulls = Repository(scratch=tmp_path, codecourt=codecourt), Pulls()
    delivery = deliver(tree, repository, pulls, Checks(result=PASSING), Copywriter(), POLICY, profiles(requests_profile), layout(codecourt), TODAY)
    assert [message for message, _ in repository.commits] == [f"Add the curated case {key}" for key in keys]
    assert delivery.url is not None
    body = pulls.opened[0][2]
    notes = body.index("## Review notes")
    assert notes < body.index(f"## {keys[0]}")
    assert f"- `{keys[0]}`:\n  - Editorial flag `answer_given_away`: the port check\n  - Templated slot `accept.response`" in body
    assert f"- `{keys[1]}`: no editorial flag, templated slot or unsure review answer" in body


def test_each_new_journey_and_case_gets_drafted_search_copy_dated_the_delivery_day(tmp_path, requests_profile, codecourt):
    tree, keys = built(codecourt, tmp_path, requests_profile, 2)
    repository, copywriter = Repository(scratch=tmp_path, codecourt=codecourt), Copywriter()
    delivery = deliver(tree, repository, Pulls(), Checks(result=PASSING), copywriter, POLICY, profiles(requests_profile), layout(codecourt), TODAY)
    assert not delivery.failed
    assert [kind for kind, _ in copywriter.asked] == ["case", "case", "journey"]
    assert f"key: {keys[0]}" in copywriter.asked[0][1] and "repository: psf/requests" in copywriter.asked[0][1]
    material = copywriter.asked[2][1]
    documents = [yaml.safe_load((tmp_path / "branch-1" / "app" / "fixtures" / "cases" / key / "case.yaml").read_text()) for key in keys]
    assert "case 1 of 2" in material and "case 2 of 2" in material
    assert all(document["situation"] in material and document["topic"] in material for document in documents)
    assert all(document["lesson"] not in material and document["directions"][0]["echo"] not in material for document in documents)
    held = yaml.safe_load((tmp_path / "branch-1" / codecourt.contract.search_copy).read_text())
    assert held["journeys"]["requests-credentials-2"] == JOURNEY.search.fields()
    assert held["cases"][keys[1]] == {"title": "case title 2", "description": "The case description 2.", "published": TODAY}
    base = yaml.safe_load((repository.base() / codecourt.contract.search_copy).read_text())
    assert all(held["cases"][key] == entry for key, entry in base["cases"].items())


def test_copy_the_model_cannot_draft_stops_the_delivery_before_any_commit_or_push(tmp_path, requests_profile, codecourt):
    tree, _ = built(codecourt, tmp_path, requests_profile, 1)
    repository, pulls = Repository(scratch=tmp_path, codecourt=codecourt), Pulls()
    delivery = deliver(tree, repository, pulls, Checks(result=PASSING), Copywriter(refuse="the title runs 61 characters, past 60"), POLICY, profiles(requests_profile), layout(codecourt), TODAY)
    assert delivery.stopped == "search_copy: the title runs 61 characters, past 60"
    assert repository.commits == [] and repository.pushed == [] and pulls.opened == []


def test_the_body_reads_a_missing_module_of_the_project_s_package_as_a_failure(requests_profile, codecourt):
    _, bundle = episode_cases(codecourt, requests_profile)[0]
    first = bundle.observations[0]
    missing = first.model_copy(update={"outcome": "errored", "exception": "ModuleNotFoundError", "detail": "No module named 'requests.compat'"})
    rebuilt = bundle.model_copy(update={"observations": (missing, *bundle.observations[1:])})
    assert "failed ModuleNotFoundError" in review_body(((rebuilt, requests_profile.packages),), ())


def track_of(root: Path, key: str) -> dict:
    return yaml.safe_load((root / "app" / "fixtures" / "journeys" / f"{key}.yaml").read_text())


def test_a_new_journey_carries_the_words_written_for_it_and_the_topics_its_cases_support(tmp_path, requests_profile, codecourt):
    tree, _ = built(codecourt, tmp_path, requests_profile, 1)
    repository = Repository(scratch=tmp_path, codecourt=codecourt)
    delivery = deliver(tree, repository, Pulls(), Checks(result=PASSING), Copywriter(), POLICY, profiles(requests_profile), layout(codecourt), TODAY)
    assert not delivery.failed
    written = track_of(tmp_path / "branch-1", "requests-credentials-2")
    assert (written["title"], written["destination"], written["introduction"]) == (JOURNEY.title, JOURNEY.destination, JOURNEY.introduction)
    assert "authentication" in written["topics"] and "unicode" not in written["topics"]


def test_words_that_no_case_supports_hold_the_delivery(tmp_path, requests_profile, codecourt):
    tree, _ = built(codecourt, tmp_path, requests_profile, 1)
    repository, pulls = Repository(scratch=tmp_path, codecourt=codecourt), Pulls()
    writer = Copywriter(draft=JOURNEY.model_copy(update={"title": "How a cookie jar evicts entries"}))
    delivery = deliver(tree, repository, pulls, Checks(result=PASSING), writer, POLICY, profiles(requests_profile), layout(codecourt), TODAY)
    assert delivery.failed and "which no case in the journey shows" in delivery.lines()[-1]
    assert repository.pushed == [] and pulls.opened == [] and repository.discarded == repository.branches


def test_what_only_a_person_can_judge_about_a_journey_heads_the_body(requests_profile, codecourt):
    _, bundle = episode_cases(codecourt, requests_profile)[0]
    body = review_body(((bundle, requests_profile.packages),), ("`requests-credentials-2`: Do they belong in one journey?",))
    assert body.index("Do they belong in one journey?") < body.index(f"## {bundle.case}")
