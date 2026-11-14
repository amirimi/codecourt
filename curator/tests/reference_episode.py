"""The reference episode of section 15, built by hand from the golden REST captures and recorded git answers.

It is a test fixture standing in for `assemble` until that lands: probes, observations and attribution are set to the
values of sections 2 and 15, and each observation's `used` is what the harness reads. At integration the real Episode
replaces it, so the tests depend only on the contracts. The cuts are made by the cut service from these records.

Record the git answers it needs into the golden store from a blobless clone of psf/requests, run from `curator/`:

    uv run python -m tests.reference_episode <clone>
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path

from pydantic import JsonValue

from curator.adapters.git_objects import LiveGit, RecordingGit, ReplayGit
from curator.adapters.http import ReplayHttp
from curator.adapters.store import FileStore
from curator.domain.contracts import (
    ArtifactVersion,
    Attribution,
    AvailabilityBasis,
    Capacity,
    Cut,
    CutOutcome,
    Episode,
    EvidenceRef,
    HistoryEvent,
    Observation,
    Probe,
    PullFile,
    PullSnapshot,
    Relationship,
    Use,
    sha256_text,
    short_id,
    version_id,
)
from curator.domain.distil import CodeInputs, Excerpts, compared_revisions, distil
from curator.domain.families import REGISTRY
from curator.domain.outcome import Abstain
from curator.domain.profile import Profile, load_profile
from curator.services.cuts import cut, gather_code
from curator.services.ports import GitObjects
from tests.conftest import CURATOR, REFERENCE


REPOSITORY = "psf/requests"
API = f"https://api.github.com/repos/{REPOSITORY}"
FETCHED = datetime(2026, 11, 13, tzinfo=UTC)
HORIZON = date(2026, 11, 13)

DD754 = "dd754d13de250a6af8a68a6a83a8b4419fd429c6"
COMMIT_3331 = "3331e2aecdbf575dd60abef4df79c52d78610a83"
HEAD_4718 = "857e9b7ac20c3accf4cc328f594aecb8b6a644a6"
BASE_4851 = "7c812e919b3cd3267c2159be96ad63fff3dd1260"
HEAD_4851 = "ea9436a5d6a5934a906e91202349aabf9af75d15"
V2200 = "bd840450c0d1e9db3bf62382c15d96378cc3a056"
V2201 = "6cfbe1aedd56f8c2f9ff8b968efe65b22669795b"
SESSIONS = "requests/sessions.py"
UTILS = "requests/utils.py"
COMPAT = "requests/compat.py"
TESTS = "tests/test_requests.py"
TARGET = f"{SESSIONS}::SessionRedirectMixin.should_strip_auth"

FORCE_PUSH_4718 = datetime(2018, 9, 14, 8, 45, 7, tzinfo=UTC)
REVIEW_4851 = datetime(2018, 10, 29, 12, 48, 17, tzinfo=UTC)
COMMIT_SEEN = {DD754: FORCE_PUSH_4718, COMMIT_3331: FORCE_PUSH_4718, HEAD_4718: FORCE_PUSH_4718, BASE_4851: REVIEW_4851, HEAD_4851: REVIEW_4851}
EDIT_4850 = datetime(2018, 10, 29, 5, 18, 37, tzinfo=UTC)

LICODE_CAPACITY = Capacity(
    decisions=(1,),
    options_per_decision=(4,),
    roles=("accept", "accept_narrower", "keep_existing", "defer"),
    files=2,
    views=3,
    changed_lines=60,
    excerpt_lines=120,
    view_lines=80,
    events=frozenset({"merged", "released", "disclosed", "reverted", "reported"}),
)

DISCRIMINATING = (
    ("https://example.com:443/foo", "https://example.com/bar"),
    ("http://example.com:80/foo", "http://example.com/bar"),
    ("https://example.com/foo", "https://example.com:443/bar"),
    ("http://example.com/foo", "http://example.com:80/bar"),
)
CONTROLS = (
    ("http://example.com/foo", "http://another.example.com/", True),
    ("https://example.com/foo", "http://example.com/bar", True),
    ("http://example.com/foo", "https://example.com/bar", False),
    ("http://example.com:80/foo", "https://example.com/bar", False),
    ("http://example.com/foo", "https://example.com:443/bar", False),
    ("http://example.com:8080/foo", "https://example.com/bar", True),
    ("http://example.com/foo", "https://example.com:8443/bar", True),
    ("http://example.com:1234/foo", "https://example.com:4321/bar", True),
)
BEFORE_FIX_LINES = (
    (120, 121, 122, 128, 132), (120, 121, 122, 128, 129, 132), (120, 121, 122, 128, 132), (120, 121, 122, 128, 129, 132),
    (120, 121, 122, 123), (120, 121, 122, 128, 132), (120, 121, 122, 128, 129, 130), (120, 121, 122, 128, 129, 130),
    (120, 121, 122, 128, 129, 130), (120, 121, 122, 128, 132), (120, 121, 122, 128, 129, 132), (120, 121, 122, 128, 132),
)
FIXED_DEFAULT = (120, 121, 122, 128, 133, 134, 135, 136, 137, 138)
FIXED_DEFAULT_CONTINUED = (120, 121, 122, 128, 129, 133, 134, 135, 136, 137, 138)
FIXED_LINES = (
    FIXED_DEFAULT, FIXED_DEFAULT_CONTINUED, FIXED_DEFAULT, FIXED_DEFAULT_CONTINUED,
    (120, 121, 122, 123), (120, 121, 122, 128, 133, 134, 135, 136, 141), (120, 121, 122, 128, 129, 130),
    (120, 121, 122, 128, 129, 130), (120, 121, 122, 128, 129, 130), (120, 121, 122, 128, 133, 134, 135, 136, 141),
    (120, 121, 122, 128, 129, 133, 134, 135, 136, 141), (120, 121, 122, 128, 133, 134, 135, 136, 141),
)
USED: dict[str, dict[str, tuple[tuple[int, int], ...]]] = {
    HEAD_4718: {SESSIONS: ((118, 132),), COMPAT: ((58, 58),)},
    BASE_4851: {SESSIONS: ((118, 132),), COMPAT: ((57, 57),)},
    HEAD_4851: {SESSIONS: ((22, 22), (118, 141)), UTILS: ((41, 41),), COMPAT: ((57, 57),)},
}
BLOBS = tuple((path, revision) for path in (SESSIONS, UTILS, TESTS) for revision in (DD754, HEAD_4718, BASE_4851, HEAD_4851))
HARNESS = sha256_text("reference fixture: values of docs/curator.md sections 2 and 15")


@dataclass(frozen=True)
class Reference:
    """The reference episode, its two pull requests as snapshots, the text of every version by SHA-256, and the code
    inputs and excerpts of each cut."""

    episode: Episode
    introducing: PullSnapshot
    fix: PullSnapshot
    texts: dict[str, str]
    code: dict[str, CodeInputs]
    excerpts: dict[str, Excerpts]

    def first(self) -> Cut:
        return self.episode.cuts[0]

    def second(self) -> Cut:
        return self.episode.cuts[1]


def golden_store() -> FileStore:
    return FileStore(REFERENCE)


def requests_profile() -> Profile:
    return load_profile(CURATOR / "profiles" / "psf-requests.yaml")


def at(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def rest(store: FileStore, path: str) -> tuple[JsonValue, str]:
    response = ReplayHttp(store).get(f"{API}/{path}", {})
    return json.loads(response.body), response.recorded.object_sha256


def normalised(text: str | None) -> str:
    return (text or "").replace("\r\n", "\n")


def text_version(kind: str, native: str, text: str, url: str, object_sha256: str, created: datetime | None, available: datetime | None, basis: AvailabilityBasis, edited: datetime | None) -> ArtifactVersion:
    digest = sha256_text(text)
    return ArtifactVersion(
        id=version_id("github", REPOSITORY, kind, native, digest),
        provider="github",
        repository=REPOSITORY,
        kind=kind,
        native_id=native,
        version_key=digest,
        url=url,
        author=None,
        agent="none",
        object_sha256=object_sha256,
        text_sha256=digest,
        created_at=created,
        edited_at=edited,
        fetched_at=FETCHED,
        available_by=available,
        availability_basis=basis,
        availability_refs=(),
        complete=True,
        use="quote",
        license=None,
    )


def git_version(kind: str, native: str, key: str, text: str, url: str, available: datetime, use: Use) -> ArtifactVersion:
    digest = sha256_text(text)
    return ArtifactVersion(
        id=version_id("git", REPOSITORY, kind, native, key),
        provider="git",
        repository=REPOSITORY,
        kind=kind,
        native_id=native,
        version_key=key,
        url=url,
        author=None,
        agent="none",
        object_sha256=hashlib.sha256(text.encode()).hexdigest(),
        text_sha256=digest,
        created_at=None,
        edited_at=None,
        fetched_at=FETCHED,
        available_by=available,
        availability_basis="git_object_at_event",
        availability_refs=(),
        complete=True,
        use=use,
        license="Apache-2.0",
    )


def snapshot(store: FileStore, number: int, version: ArtifactVersion, closes: tuple[int, ...], references: tuple[int, ...], commit_versions: dict[str, str]) -> PullSnapshot:
    pull, _ = rest(store, f"pulls/{number}")
    commits, _ = rest(store, f"pulls/{number}/commits?per_page=100")
    files, _ = rest(store, f"pulls/{number}/files?per_page=100")
    assert isinstance(pull, dict) and isinstance(commits, list) and isinstance(files, list)
    shas = tuple(str(entry["sha"]) for entry in commits if isinstance(entry, dict))
    return PullSnapshot(
        repository=REPOSITORY,
        number=number,
        version=version.id,
        title=str(pull["title"]),
        body_version=version.id,
        author=None,
        created_at=at(str(pull["created_at"])),
        merged_at=at(str(pull["merged_at"])),
        merge_commit=str(pull["merge_commit_sha"]),
        base_ref="master",
        head=str(pull["head"]["sha"]),
        commits=shas,
        commit_versions=tuple(commit_versions[sha] for sha in shas),
        files=tuple(
            PullFile(path=str(entry["filename"]), status=str(entry["status"]), additions=int(entry["additions"]), deletions=int(entry["deletions"]), previous_path=None)
            for entry in files if isinstance(entry, dict)
        ),
        reviews=(),
        review_comments=(),
        issue_comments=(),
        timeline=(),
        closes=closes,
        references=references,
        complete={"commits": True, "files": True, "reviews": True, "review_comments": True, "issue_comments": True, "timeline": True},
    )


def pull_version(store: FileStore, number: int) -> tuple[ArtifactVersion, str]:
    pull, object_sha256 = rest(store, f"pulls/{number}")
    assert isinstance(pull, dict)
    text = normalised(str(pull["body"]))
    created = at(str(pull["created_at"]))
    return text_version("pull", str(number), text, str(pull["html_url"]), object_sha256, created, created, "never_edited", None), text


def issue_version(store: FileStore, number: int, available: datetime | None, basis: AvailabilityBasis, edited: datetime | None) -> tuple[ArtifactVersion, str]:
    issue, object_sha256 = rest(store, f"issues/{number}")
    assert isinstance(issue, dict)
    text = normalised(str(issue["body"]))
    return text_version("issue", str(number), text, str(issue["html_url"]), object_sha256, at(str(issue["created_at"])), available, basis, edited), text


def event(kind: str, moment: datetime, basis: str, subject: str, number: int | None, release: str | None) -> HistoryEvent:
    return HistoryEvent(id=short_id("ev", kind, subject, moment.isoformat()), kind=kind, at=moment, at_basis=basis, subject=subject, number=number, release=release)


def probe(arguments: tuple[str, str], asserted: bool, tests: str, test_version: str) -> Probe:
    call = f"should_strip_auth('{arguments[0]}', '{arguments[1]}')"
    line = next(number for number, text in enumerate(tests.splitlines(), start=1) if f"'{arguments[0]}', '{arguments[1]}'" in text)
    selected = tests.splitlines(keepends=True)[line - 1]
    return Probe(
        id=short_id("probe", TARGET, call),
        tier="harness",
        target=TARGET,
        args=arguments,
        self_attrs={},
        read="return",
        asserted=asserted,
        origin="test_diff",
        origin_ref=EvidenceRef(version_id=test_version, start=line, end=line, sha256=sha256_text(selected)),
        overlay=None,
    )


def observation(probe_id: str, revision: str, value: bool | None, lines: tuple[int, ...]) -> Observation:
    outcome = "value"
    if value is None:
        outcome = "absent"
    return Observation(
        id=short_id("obs", probe_id, revision),
        probe_id=probe_id,
        revision=revision,
        outcome=outcome,
        value=value,
        exception=None,
        detail=None,
        lines=lines,
        used=USED.get(revision, {}),
        harness_sha256=HARNESS,
        image="reference-fixture",
        environment=None,
        repeats=2,
    )


def observations(probes: tuple[Probe, ...]) -> tuple[Observation, ...]:
    expected = [True] * len(DISCRIMINATING) + [strips for _, _, strips in CONTROLS]
    fixed = [False] * len(DISCRIMINATING) + [strips for _, _, strips in CONTROLS]
    found: list[Observation] = []
    for index, entry in enumerate(probes):
        found.append(observation(entry.id, DD754, None, ()))
        found.append(observation(entry.id, HEAD_4718, expected[index], BEFORE_FIX_LINES[index]))
        found.append(observation(entry.id, BASE_4851, expected[index], BEFORE_FIX_LINES[index]))
        found.append(observation(entry.id, HEAD_4851, fixed[index], FIXED_LINES[index]))
    return tuple(found)


def relationship(source: str, target: str, kind: str, state: str, method: str, basis: tuple[str, ...]) -> Relationship:
    return Relationship(source=source, target=target, kind=kind, state=state, method=method, basis=basis)


def build(git: GitObjects, store: FileStore) -> Reference:
    texts: dict[str, str] = {}
    pull_4718, body_4718 = pull_version(store, 4718)
    pull_4851, body_4851 = pull_version(store, 4851)
    issue_4850, body_4850 = issue_version(store, 4850, EDIT_4850, "edit_history", EDIT_4850)
    issue_4716, body_4716 = issue_version(store, 4716, None, "unknown", None)
    for version, text in ((pull_4718, body_4718), (pull_4851, body_4851), (issue_4850, body_4850), (issue_4716, body_4716)):
        texts[sha256_text(text)] = text
    versions = [pull_4718, pull_4851, issue_4850, issue_4716]
    commit_versions: dict[str, str] = {}
    for sha in (COMMIT_3331, HEAD_4718, HEAD_4851):
        info = git.commit(sha)
        assert info is not None, f"{sha} is not readable"
        version = git_version("commit", sha, sha, info.message, f"https://github.com/{REPOSITORY}/commit/{sha}", COMMIT_SEEN[sha], "excerpt")
        versions.append(version)
        commit_versions[sha] = version.id
        texts[sha256_text(info.message)] = info.message
    blob_versions: dict[tuple[str, str], str] = {}
    blob_texts: dict[tuple[str, str], str] = {}
    for path, revision in BLOBS:
        data = git.blob(revision, path)
        assert data is not None, f"{path} is missing at {revision}"
        text = data.decode()
        blob_texts[(path, revision)] = text
        version = git_version("blob", f"{path}@{revision}", hashlib.sha256(data).hexdigest(), text, f"https://github.com/{REPOSITORY}/blob/{revision}/{path}", COMMIT_SEEN[revision], "excerpt")
        versions.append(version)
        blob_versions[(path, revision)] = version.id
        texts[sha256_text(text)] = text
    history: dict[str, ArtifactVersion] = {}
    for tag, commit, released in (("v2.20.0", V2200, datetime(2018, 10, 18, tzinfo=UTC)), ("v2.20.1", V2201, datetime(2018, 11, 8, tzinfo=UTC))):
        data = git.blob(commit, "HISTORY.md")
        assert data is not None
        text = data.decode()
        version = git_version("blob", f"HISTORY.md@{commit}", hashlib.sha256(data).hexdigest(), text, f"https://github.com/{REPOSITORY}/blob/{commit}/HISTORY.md", released, "quote")
        versions.append(version)
        history[tag] = version
        texts[sha256_text(text)] = text
    tests_text = blob_texts[(TESTS, HEAD_4851)]
    probes = tuple(
        [probe(arguments, False, tests_text, blob_versions[(TESTS, HEAD_4851)]) for arguments in DISCRIMINATING]
        + [probe((old, new), strips, tests_text, blob_versions[(TESTS, HEAD_4851)]) for old, new, strips in CONTROLS]
    )
    discriminating = tuple(entry.id for entry in probes[:len(DISCRIMINATING)])
    found = observations(probes)
    merged_4718 = event("merged", at("2018-09-14T12:08:05Z"), "api_event", pull_4718.id, 4718, None)
    merged_4851 = event("merged", at("2018-10-29T12:48:37Z"), "api_event", pull_4851.id, 4851, None)
    events = (
        event("opened", at("2018-06-28T14:48:34Z"), "api_event", pull_4718.id, 4718, None),
        merged_4718,
        event("released", datetime(2018, 10, 18, tzinfo=UTC), "tag_notes", history["v2.20.0"].id, None, "v2.20.0"),
        event("reported", at("2018-10-29T05:18:11Z"), "api_event", issue_4850.id, 4850, None),
        event("opened", at("2018-10-29T06:34:28Z"), "api_event", pull_4851.id, 4851, None),
        merged_4851,
        event("released", datetime(2018, 11, 8, tzinfo=UTC), "tag_notes", history["v2.20.1"].id, None, "v2.20.1"),
    )
    behaviour = tuple(entry.id for entry in found if entry.probe_id in discriminating and entry.revision in (BASE_4851, HEAD_4851))
    relationships = (
        relationship(pull_4718.id, issue_4716.id, "closes", "explicit", "closing_keyword", ()),
        relationship(pull_4851.id, issue_4850.id, "closes", "explicit", "timeline", ()),
        relationship(pull_4851.id, pull_4718.id, "references", "explicit", "timeline", ()),
        relationship(pull_4718.id, commit_versions[HEAD_4718], "introduces", "corroborated", "behaviour", behaviour),
        relationship(pull_4851.id, pull_4718.id, "corrects", "corroborated", "behaviour", behaviour),
        relationship(history["v2.20.0"].id, pull_4718.id, "releases", "explicit", "tag_contains", ()),
        relationship(history["v2.20.1"].id, pull_4851.id, "releases", "explicit", "tag_contains", ()),
    )
    episode = Episode(
        id=short_id("episode", REPOSITORY, "4851"),
        profile="psf-requests",
        seed="4851",
        versions=tuple(versions),
        relationships=relationships,
        events=events,
        probes=probes,
        observations=found,
        discriminating=discriminating,
        attribution=Attribution(result="introduced_with_target", commit=HEAD_4718, pull=4718, probes=discriminating, probed=2, path=(BASE_4851, HEAD_4718)),
        cuts=(),
        outcomes=(),
        horizon=HORIZON,
    )
    introducing = snapshot(store, 4718, pull_4718, (4716,), (), commit_versions)
    fix = snapshot(store, 4851, pull_4851, (4850,), (4718,), commit_versions)
    return with_cuts(episode, introducing, fix, git, texts)


def with_cuts(episode: Episode, introducing: PullSnapshot, fix: PullSnapshot, git: GitObjects, texts: dict[str, str]) -> Reference:
    profile = requests_profile()
    first_family, second_family = REGISTRY.get("F1"), REGISTRY.get("F2")
    assert first_family is not None and second_family is not None
    first = cut(episode, first_family, introducing, None, git, LICODE_CAPACITY, profile)
    assert not isinstance(first, Abstain), first
    second = cut(episode, second_family, fix, first, git, LICODE_CAPACITY, profile)
    assert not isinstance(second, Abstain), second
    episode = episode.model_copy(update={
        "cuts": (first, second),
        "outcomes": (CutOutcome(cut=first.id, outcome="merged_then_fixed"), CutOutcome(cut=second.id, outcome="merged")),
    })
    code: dict[str, CodeInputs] = {}
    excerpts: dict[str, Excerpts] = {}
    for record in (first, second):
        assert record.code is not None
        compared = compared_revisions(record, episode.cuts)
        code[record.id] = gather_code(git, record.code, compared or (), profile)
        distilled = distil(episode, record, LICODE_CAPACITY, code[record.id], compared)
        assert not isinstance(distilled, Abstain), distilled
        excerpts[record.id] = distilled
        texts.update(distilled.texts)
    return Reference(episode=episode, introducing=introducing, fix=fix, texts=texts, code=code, excerpts=excerpts)


@cache
def reference() -> Reference:
    store = golden_store()
    return build(ReplayGit(store, REPOSITORY), store)


def record(clone: Path) -> Reference:
    store = golden_store()
    return build(RecordingGit(LiveGit(clone), store, REPOSITORY), store)


@dataclass(frozen=True)
class Repair:
    """The reference fix cut as a repair shown alone, against its own base."""

    episode: Episode
    cut: Cut
    code: CodeInputs
    excerpts: Excerpts
    texts: dict[str, str]


@cache
def repair() -> Repair:
    built = reference()
    store = golden_store()
    git = ReplayGit(store, REPOSITORY)
    profile = requests_profile()
    family = REGISTRY.get("F3")
    assert family is not None
    record = cut(built.episode, family, built.fix, None, git, LICODE_CAPACITY, profile)
    assert not isinstance(record, Abstain), record
    episode = built.episode.model_copy(update={"cuts": (*built.episode.cuts, record)})
    assert record.code is not None
    compared = compared_revisions(record, episode.cuts)
    code = gather_code(git, record.code, compared or (), profile)
    distilled = distil(episode, record, LICODE_CAPACITY, code, compared)
    assert not isinstance(distilled, Abstain), distilled
    return Repair(episode=episode, cut=record, code=code, excerpts=distilled, texts={**built.texts, **distilled.texts})


if __name__ == "__main__":
    recorded = record(Path(sys.argv[1]))
    print(f"Recorded the reference episode's git answers: cuts {[entry.code for entry in recorded.episode.cuts]}")
