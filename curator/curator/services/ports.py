"""The protocols services receive their adapters through, so every test runs with fakes and no network.

Each live adapter has a replay twin that answers from the store alone, which is what `curator replay` and the
offline suite use."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol, TypeVar

from inference.contracts import FailureKind
from pydantic import BaseModel

from curator.domain.dependencies import EnvironmentLock, EnvironmentSpec, Unresolved
from curator.domain.go_modules import GoModules, ModuleLock
from curator.domain.profile import Profile
from curator.domain.runs import ModelCall
from curator.domain.journey_copy import JourneyDraft
from curator.domain.search_copy import SearchEntry

from curator.domain.contracts import (
    ArtifactVersion,
    SourceResult,
    CaseDraft,
    Capacity,
    Evidence,
    GateResult,
    GitAnswer,
    JourneyPlan,
    Observation,
    Probe,
    RecordedResponse,
    SlotLimits,
    Unrendered,
    Usage,
)


class Store(Protocol):
    def put_object(self, data: bytes) -> str: ...

    def get_object(self, sha256: str) -> bytes: ...

    def has_object(self, sha256: str) -> bool: ...

    def record_version(self, version: ArtifactVersion) -> None: ...

    def versions(self, repository: str | None, kind: str | None, native_id: str | None) -> Iterator[ArtifactVersion]: ...

    def commit_job(self, run_id: str, key: str, result: str) -> None: ...

    def find_job(self, key: str) -> str | None: ...

    def record_response(self, response: RecordedResponse) -> None: ...

    def response(self, method: str, url: str, request_sha256: str | None) -> RecordedResponse | None: ...

    def record_git(self, repository: str, answer: GitAnswer) -> None: ...

    def git_answer(self, repository: str, operation: str, arguments: tuple[str, ...]) -> GitAnswer | None: ...

    def record_call(self, run_id: str, call: ModelCall) -> None: ...


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes
    recorded: RecordedResponse


class Http(Protocol):
    def get(self, url: str, headers: dict[str, str]) -> HttpResponse: ...

    def post(self, url: str, body: bytes, headers: dict[str, str]) -> HttpResponse: ...


@dataclass(frozen=True)
class CommitInfo:
    sha: str
    parents: tuple[str, ...]
    tree: str
    message: str
    committed_at: datetime


@dataclass(frozen=True)
class TagRef:
    name: str
    commit: str


@dataclass(frozen=True)
class FileCommit:
    """One commit that changed a file, with the path the file had there, since renames are followed."""

    sha: str
    path: str


class GitObjects(Protocol):
    """Read access to one repository's object graph. A commit absent from every ref is fetched by hash."""

    def commit(self, sha: str) -> CommitInfo | None: ...

    def blob(self, commit: str, path: str) -> bytes | None: ...

    def changed_paths(self, commit: str, parent: str) -> tuple[str, ...]: ...

    def merge_base(self, left: str, right: str) -> str | None: ...

    def is_ancestor(self, ancestor: str, descendant: str) -> bool: ...

    def pull_head(self, number: int) -> str | None: ...

    def tags(self, pattern: str) -> tuple[TagRef, ...]: ...

    def commits_between(self, base: str, head: str) -> tuple[str, ...]: ...

    def paths(self, commit: str, prefix: str) -> tuple[str, ...]: ...

    def head(self, branch: str) -> str: ...

    def file_log(self, head: str, path: str) -> tuple[FileCommit, ...]: ...

    def blame(self, commit: str, path: str) -> tuple[str, ...]: ...


@dataclass(frozen=True)
class ProbeRun:
    """Probes run against one revision's files, given as upstream path and bytes."""

    revision: str
    files: dict[str, bytes]
    probes: tuple[Probe, ...]


class Sandbox(Protocol):
    def observe(self, run: ProbeRun) -> tuple[Observation, ...]: ...


@dataclass(frozen=True)
class PythonSetting:
    """What a Python revision's tests run in: what its dependency files ask for and the pins that resolved to."""

    spec: EnvironmentSpec
    environment: EnvironmentLock


@dataclass(frozen=True)
class SuiteRun[Setting]:
    """Tier-2 probes run at one revision with the overlay laid over its tree, in the setting its language needs."""

    revision: str
    overlay: dict[str, bytes | None]
    probes: tuple[Probe, ...]
    setting: Setting


class SuiteRunner[Setting](Protocol):
    def run(self, run: SuiteRun[Setting]) -> tuple[Observation, ...]: ...


class Settings[Setting](Protocol):
    """The setting each revision's tests run in, or why it has none."""

    def at(self, revision: str, probes: tuple[Probe, ...]) -> Setting | Unresolved: ...


class Environments(Protocol):
    def resolve(self, spec: EnvironmentSpec) -> EnvironmentLock: ...


class ModuleDownloads(Protocol):
    def resolve(self, modules: GoModules) -> ModuleLock: ...


class Trees(Protocol):
    """A revision's whole tree, written into a directory. Only live test runs need it."""

    def export(self, revision: str, directory: Path) -> None: ...


Answer = TypeVar("Answer", bound=BaseModel)


@dataclass(frozen=True)
class ModelRequest:
    """One request. `content` is sent first and, when `cached`, marked for the provider's prompt cache, so a repair
    round that sends the same brief again reads it from the cache. `tail` follows it uncached. `block` names what the
    cached prefix holds, so a later request naming the same block is expected to read it from the cache."""

    stage: str
    system: str
    content: str
    tail: str
    cached: bool
    block: str
    max_tokens: int
    seconds: float


class Model(Protocol):
    """One structured request. A refusal raises `ModelRefused`, and a reply that breaks its schema raises
    `ModelOutputInvalid`. Replies are stored as received and replayed by job key."""

    def ask(self, request: ModelRequest, output: type[Answer]) -> tuple[Answer, Usage]: ...


class SourceReader(Protocol):
    """The collect zone as later stages see it: snapshots of pull requests and issues, the text of a stored version,
    the pull requests that contain a commit, and the repository's advisories. Each call stores what it reads."""

    def pull(self, repository: str, number: int) -> SourceResult: ...

    def issue(self, repository: str, number: int) -> SourceResult: ...

    def text(self, version_id: str) -> str | None: ...

    def version(self, version_id: str) -> ArtifactVersion | None: ...

    def commit_pulls(self, repository: str, sha: str) -> tuple[int, ...]: ...

    def advisories(self, repository: str) -> SourceResult: ...


class CaseAdapter(Protocol):
    name: str

    def capacity(self) -> Capacity: ...

    def limits(self) -> SlotLimits: ...

    def render(self, plan: JourneyPlan, evidence: Evidence) -> CaseDraft | Unrendered: ...

    def check(self, tree: Path) -> tuple[GateResult, ...]: ...


class Copywriter(Protocol):
    """The words a delivery adds: a case's search entry, or all a new journey says about itself. `check` names what is
    wrong with a journey's draft. Either raises `CopyRefused` with the reason when no draft passes."""

    def case(self, material: str) -> SearchEntry: ...

    def journey(self, material: str, check: Callable[[JourneyDraft], tuple[str, ...]]) -> JourneyDraft: ...


class CopyRefused(RuntimeError):
    """The model gave no search entry within the contract's limits, with the reason."""


class ModelFailed(RuntimeError):
    """A request that was sent and gave no usable reply: how it failed, and the usage the reply reported, if any."""

    def __init__(self, detail: str, failure: FailureKind, usage: Usage | None = None) -> None:
        super().__init__(detail)
        self.failure = failure
        self.usage = usage


class ModelRefused(ModelFailed):
    def __init__(self, detail: str, usage: Usage | None = None) -> None:
        super().__init__(detail, "refused", usage)


class ModelOutputInvalid(ModelFailed):
    pass


class ModelLimited(RuntimeError):
    """The route's usage limit is reached until `resets`, as the route gave it. The run ends there and a later run
    tries the function again."""

    def __init__(self, resets: str) -> None:
        super().__init__(f"the model's usage limit is reached until {resets}")
        self.resets = resets


class ReplayMiss(RuntimeError):
    """Replay was asked for something the store never recorded."""


class DeliveryRepository(Protocol):
    """The CodeCourt repository a delivery branches from: the cases on its base, one worktree per delivery branch, and the
    existing files a branch changed or deleted."""

    def base_cases(self) -> frozenset[str]: ...

    def base_file(self, path: str) -> bytes | None: ...

    def branch(self, name: str) -> Path: ...

    def commit(self, root: Path, message: str) -> None: ...

    def modified(self, root: Path) -> tuple[str, ...]: ...

    def push(self, root: Path, name: str) -> None: ...

    def discard(self, root: Path, name: str) -> None: ...


class PullRequests(Protocol):
    """The owner's pull requests: the cases open curator pull requests already carry, and opening a new one."""

    def open_cases(self) -> frozenset[str]: ...

    def open(self, branch: str, title: str, body: str) -> str: ...


class AppChecks(Protocol):
    """CodeCourt's own steps on a checkout, run with that checkout's application code: rendering its link-preview cards,
    then its fixture check, its evidence checks and the tests that read fixtures."""

    def render_cards(self, root: Path) -> GateResult: ...

    def check(self, root: Path, profile: Profile) -> tuple[GateResult, ...]: ...


class Partials(Protocol):
    """Runs probes on a partial version of a change: a revision's files with some of them replaced."""

    def observe(self, probes: tuple[Probe, ...], revision: str, texts: dict[str, str], label: str) -> tuple[Observation, ...]: ...
