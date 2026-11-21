"""The content-addressed file store at `$CURATOR_HOME`: raw objects addressed by SHA-256 and append-only JSON Lines
journals. There is no database. Beside the versions, seeds, jobs and usage the rulebook lists, two journals let replay
answer without the network: every HTTP exchange and every git answer, each pointing at the bytes it returned."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import IO

from pydantic import ValidationError

from curator.adapters.model import StoredReply
from curator.domain.contracts import ArtifactVersion, GitAnswer, RecordedResponse, Usage
from curator.domain.evals import EvalReport
from curator.domain.runs import RunManifest


class StoreLocked(RuntimeError):
    pass


class ObjectCorrupt(RuntimeError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def append_line(path: Path, line: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as journal:
        journal.write(line + "\n")


def read_lines(path: Path) -> Iterator[str]:
    if not path.is_file():
        return
    with path.open() as journal:
        for line in journal:
            if line.strip():
                yield line


def write_atomically(path: Path, data: bytes) -> None:
    """Write to a temporary name beside the target and rename, so a reader sees all of it or none."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def request_key(method: str, url: str, request_sha256: str | None) -> tuple[str, str, str]:
    return (method, url, request_sha256 or "")


@dataclass
class FileStore:
    root: Path
    responses_index: dict[tuple[str, str, str], RecordedResponse] | None = field(default=None, repr=False)
    git_index: dict[tuple[str, str, tuple[str, ...]], GitAnswer] = field(default_factory=dict, repr=False)
    git_loaded: set[str] = field(default_factory=set, repr=False)

    def object_path(self, sha256: str) -> Path:
        return self.root / "objects" / sha256[:2] / sha256

    def put_object(self, data: bytes) -> str:
        sha256 = sha256_bytes(data)
        path = self.object_path(sha256)
        if not path.is_file():
            write_atomically(path, data)
        return sha256

    def get_object(self, sha256: str) -> bytes:
        data = self.object_path(sha256).read_bytes()
        if sha256_bytes(data) != sha256:
            raise ObjectCorrupt(f"object {sha256} no longer matches its hash")
        return data

    def has_object(self, sha256: str) -> bool:
        return self.object_path(sha256).is_file()

    def record_version(self, version: ArtifactVersion) -> None:
        append_line(self.root / "versions.jsonl", version.model_dump_json())

    def versions(self, repository: str | None, kind: str | None, native_id: str | None) -> Iterator[ArtifactVersion]:
        """Every recorded version matching the filter, the latest record of each id winning."""
        latest: dict[str, ArtifactVersion] = {}
        for line in read_lines(self.root / "versions.jsonl"):
            version = ArtifactVersion.model_validate_json(line)
            latest[version.id] = version
        for version in latest.values():
            if repository is not None and version.repository != repository:
                continue
            if kind is not None and version.kind != kind:
                continue
            if native_id is not None and version.native_id != native_id:
                continue
            yield version

    def job_path(self, run_id: str, key: str) -> Path:
        return self.root / "runs" / run_id / "jobs" / f"{key}.json"

    def commit_job(self, run_id: str, key: str, result: str) -> None:
        write_atomically(self.job_path(run_id, key), result.encode())

    def find_job(self, key: str) -> str | None:
        runs = self.root / "runs"
        if not runs.is_dir():
            return None
        for run in sorted(runs.iterdir()):
            path = run / "jobs" / f"{key}.json"
            if path.is_file():
                return path.read_text()
        return None

    def load_responses(self) -> dict[tuple[str, str, str], RecordedResponse]:
        if self.responses_index is None:
            index: dict[tuple[str, str, str], RecordedResponse] = {}
            for line in read_lines(self.root / "requests.jsonl"):
                recorded = RecordedResponse.model_validate_json(line)
                index[request_key(recorded.method, recorded.url, recorded.request_sha256)] = recorded
            self.responses_index = index
        return self.responses_index

    def record_response(self, response: RecordedResponse) -> None:
        append_line(self.root / "requests.jsonl", response.model_dump_json())
        self.load_responses()[request_key(response.method, response.url, response.request_sha256)] = response

    def response(self, method: str, url: str, request_sha256: str | None) -> RecordedResponse | None:
        return self.load_responses().get(request_key(method, url, request_sha256))

    def recorded_until(self) -> datetime | None:
        """When the last recorded response arrived, or None when the store holds none."""
        responses = self.load_responses().values()
        if not responses:
            return None
        return max(response.fetched_at for response in responses)

    def git_journal(self, repository: str) -> Path:
        return self.root / "git" / f"{repository.replace('/', '-').lower()}.jsonl"

    def load_git(self, repository: str) -> None:
        if repository in self.git_loaded:
            return
        for line in read_lines(self.git_journal(repository)):
            answer = GitAnswer.model_validate_json(line)
            self.git_index[(repository, answer.operation, answer.arguments)] = answer
        self.git_loaded.add(repository)

    def record_git(self, repository: str, answer: GitAnswer) -> None:
        self.load_git(repository)
        key = (repository, answer.operation, answer.arguments)
        if key in self.git_index:
            return
        append_line(self.git_journal(repository), answer.model_dump_json())
        self.git_index[key] = answer

    def git_answer(self, repository: str, operation: str, arguments: tuple[str, ...]) -> GitAnswer | None:
        self.load_git(repository)
        return self.git_index.get((repository, operation, arguments))

    def record_usage(self, run_id: str, stage: str, usage: Usage) -> None:
        append_line(self.root / "runs" / run_id / "usage.jsonl", json.dumps({"stage": stage, **usage.model_dump(mode="json")}))

    def usage(self, run_id: str) -> tuple[tuple[str, Usage], ...]:
        """What each model stage of a run cost, as `RecordedModel` recorded it, in order."""
        found = []
        for line in read_lines(self.root / "runs" / run_id / "usage.jsonl"):
            entry = json.loads(line)
            stage = entry.pop("stage")
            found.append((stage, Usage.model_validate(entry)))
        return tuple(found)

    def eval_path(self, eval_id: str) -> Path:
        return self.root / "evals" / eval_id / "report.json"

    def new_eval_id(self, started: datetime) -> str:
        stem = f"eval-{started.strftime('%Y%m%dT%H%M%S')}"
        found, counter = stem, 1
        while self.eval_path(found).parent.exists():
            counter += 1
            found = f"{stem}-{counter}"
        return found

    def write_eval(self, report: EvalReport) -> None:
        write_atomically(self.eval_path(report.id), eval_json(report))

    def eval_report(self, eval_id: str) -> EvalReport | None:
        path = self.eval_path(eval_id)
        if not path.is_file():
            return None
        return EvalReport.model_validate_json(path.read_text())

    def eval_reports(self) -> tuple[EvalReport, ...]:
        found = (EvalReport.model_validate_json(path.read_text()) for path in (self.root / "evals").glob("*/report.json"))
        return tuple(sorted(found, key=lambda report: (report.created_at, report.id)))

    def manifest_path(self, run_id: str) -> Path:
        return self.root / "runs" / run_id / "manifest.json"

    def new_run_id(self, command: str, started: datetime) -> str:
        """`<command>-<UTC time>`, with a counter after it when a run of that name already left a manifest."""
        stem = f"{command.replace(' ', '-')}-{started.strftime('%Y%m%dT%H%M%S')}"
        found, counter = stem, 1
        while self.manifest_path(found).exists():
            counter += 1
            found = f"{stem}-{counter}"
        return found

    def write_manifest(self, manifest: RunManifest) -> None:
        write_atomically(self.manifest_path(manifest.id), (manifest.model_dump_json(indent=2) + "\n").encode())

    def manifest(self, run_id: str) -> RunManifest | None:
        path = self.manifest_path(run_id)
        if not path.is_file():
            return None
        return RunManifest.model_validate_json(path.read_text())

    def manifests(self) -> tuple[RunManifest, ...]:
        found = (RunManifest.model_validate_json(path.read_text()) for path in (self.root / "runs").glob("*/manifest.json"))
        return tuple(sorted(found, key=lambda manifest: (manifest.started_at, manifest.id)))


LICODE_ENVIRONMENT = "licode-environment"


def is_model_reply(path: Path) -> bool:
    try:
        StoredReply.model_validate_json(path.read_text())
    except ValidationError:
        return False
    return True


def eval_json(report: EvalReport) -> bytes:
    return (report.model_dump_json(indent=2) + "\n").encode()


def link_or_copy(source: str, target: str) -> None:
    """A hard link when both paths share a filesystem, and a copy otherwise."""
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)


def copy_journal(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def copy_store(source: FileStore, target: Path, keep_replies: bool) -> FileStore:
    """A store at `target` that answers every GitHub, git and sandbox question `source` answers, with its model replies
    only when `keep_replies`. Objects never change once written, so they are linked. Journals and run records are
    appended to, so they are copied. LiCode's interpreter is linked, and clones, environments and scratch trees stay
    behind, since a replay never reads them."""
    assert not target.exists(), f"{target} already exists"
    if (source.root / "objects").is_dir():
        shutil.copytree(source.root / "objects", target / "objects", copy_function=link_or_copy)
    for journal in sorted(source.root.glob("*.jsonl")):
        copy_journal(journal, target / journal.name)
    for journal in sorted((source.root / "git").glob("*.jsonl")):
        copy_journal(journal, target / "git" / journal.name)
    for path in sorted((source.root / "runs").rglob("*")):
        if path.is_file() and (keep_replies or not (path.parent.name == "jobs" and is_model_reply(path))):
            copy_journal(path, target / path.relative_to(source.root))
    target.mkdir(parents=True, exist_ok=True)
    environment = source.root / LICODE_ENVIRONMENT
    if environment.exists():
        (target / LICODE_ENVIRONMENT).symlink_to(environment.resolve(), target_is_directory=True)
    return FileStore(target)


@dataclass
class WriterLock:
    """One writer at a time: `flock` on `$CURATOR_HOME/lock`, refused at once when another process holds it."""

    root: Path
    handle: IO[str] | None = None

    def __enter__(self) -> WriterLock:
        self.root.mkdir(parents=True, exist_ok=True)
        handle = (self.root / "lock").open("w")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as held:
            handle.close()
            raise StoreLocked(f"another curator process holds {self.root / 'lock'}") from held
        self.handle = handle
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None) -> None:
        assert self.handle is not None
        fcntl.flock(self.handle, fcntl.LOCK_UN)
        self.handle.close()
        self.handle = None
