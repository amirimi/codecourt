"""Freezes a build that passed in a working store into a golden store holding only what the build reads.

The build is replayed from the working store through a store that copies every object, version, exchange, git
answer and job it touches into the target. The target then replays the same build alone.

    uv run python -m tests.golden.freeze_build <working store> <fixture tree> psf-requests <path>::<function> reference-build <codecourt checkout>
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from curator.adapters.store import FileStore
from curator.domain.contracts import ArtifactVersion, GitAnswer, RecordedResponse
from curator.domain.runs import ModelCall
from curator.adapters.codecourt_contract import open_checkout
from curator.commands.building import build_function
from curator.commands.wiring import codecourt_target, policy_and_profile, published_by, recorded_time, replay_adapters


HERE = Path(__file__).parent
FROZEN_RUN = "frozen"


@dataclass
class CopyingStore:
    """Reads from the source and keeps a copy of everything read in the target. Writes go to the target."""

    source: FileStore
    target: FileStore

    def put_object(self, data: bytes) -> str:
        return self.target.put_object(data)

    def get_object(self, sha256: str) -> bytes:
        if self.target.has_object(sha256):
            return self.target.get_object(sha256)
        data = self.source.get_object(sha256)
        self.target.put_object(data)
        return data

    def has_object(self, sha256: str) -> bool:
        return self.target.has_object(sha256) or self.source.has_object(sha256)

    def record_version(self, version: ArtifactVersion) -> None:
        self.target.record_version(version)

    def versions(self, repository: str | None, kind: str | None, native_id: str | None) -> Iterator[ArtifactVersion]:
        known = {version.id for version in self.target.versions(repository, kind, native_id)}
        for version in self.source.versions(repository, kind, native_id):
            if version.id not in known:
                self.target.record_version(version)
                if self.source.has_object(version.object_sha256):
                    self.get_object(version.object_sha256)
                if version.text_sha256 is not None and self.source.has_object(version.text_sha256):
                    self.get_object(version.text_sha256)
        yield from self.target.versions(repository, kind, native_id)

    def commit_job(self, run_id: str, key: str, result: str) -> None:
        self.target.commit_job(run_id, key, result)

    def find_job(self, key: str) -> str | None:
        found = self.target.find_job(key)
        if found is not None:
            return found
        found = self.source.find_job(key)
        if found is not None:
            self.target.commit_job(FROZEN_RUN, key, found)
        return found

    def record_response(self, response: RecordedResponse) -> None:
        self.target.record_response(response)

    def response(self, method: str, url: str, request_sha256: str | None) -> RecordedResponse | None:
        found = self.target.response(method, url, request_sha256)
        if found is not None:
            return found
        found = self.source.response(method, url, request_sha256)
        if found is not None:
            self.get_object(found.object_sha256)
            self.target.record_response(found)
        return found

    def record_git(self, repository: str, answer: GitAnswer) -> None:
        self.target.record_git(repository, answer)

    def git_answer(self, repository: str, operation: str, arguments: tuple[str, ...]) -> GitAnswer | None:
        found = self.target.git_answer(repository, operation, arguments)
        if found is not None:
            return found
        found = self.source.git_answer(repository, operation, arguments)
        if found is not None:
            if found.object_sha256 is not None:
                self.get_object(found.object_sha256)
            self.target.record_git(repository, found)
        return found

    def record_call(self, run_id: str, call: ModelCall) -> None:
        self.target.record_call(run_id, call)


def freeze(source: Path, tree: Path, profile_key: str, function: str, name: str, codecourt: Path) -> None:
    """The build replayed from the working store at the moment the store last recorded a response, copying all it
    reads into the target."""
    target = HERE / name
    if target.exists():
        shutil.rmtree(target)
    working = FileStore(source)
    store = CopyingStore(source=working, target=FileStore(target))
    _, profile = policy_and_profile(profile_key)
    adapter = codecourt_target(working, open_checkout(codecourt), profile)
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "tree"
        shutil.copytree(tree, copy)
        report = build_function(replay_adapters(store, profile, adapter, recorded_time(working), published_by(adapter)), profile_key, function, copy, 3.0, FROZEN_RUN)
    print(f"froze {name}: passed {[build.passed for build in report.builds]}")


if __name__ == "__main__":
    freeze(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5], Path(sys.argv[6]))
