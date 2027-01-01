"""A store that answers from another one and keeps a copy of each answer it gives, so what a replay reads becomes an
archive that holds that much and nothing more."""

from __future__ import annotations

from dataclasses import dataclass, field

from curator.adapters.store import FileStore, link_or_copy, request_key
from curator.domain.contracts import GitAnswer, RecordedResponse

ARCHIVE_RUN = "archive"


@dataclass(kw_only=True)
class CopyingStore(FileStore):
    copy: FileStore
    copied_responses: set[tuple[str, str, str]] = field(default_factory=set, repr=False)

    def get_object(self, sha256: str) -> bytes:
        data = super().get_object(sha256)
        target = self.copy.object_path(sha256)
        if not target.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            link_or_copy(str(self.object_path(sha256)), str(target))
        return data

    def find_job(self, key: str) -> str | None:
        found = super().find_job(key)
        if found is not None and not self.copy.job_path(ARCHIVE_RUN, key).is_file():
            self.copy.commit_job(ARCHIVE_RUN, key, found)
        return found

    def response(self, method: str, url: str, request_sha256: str | None) -> RecordedResponse | None:
        found = super().response(method, url, request_sha256)
        key = request_key(method, url, request_sha256)
        if found is not None and key not in self.copied_responses:
            self.copied_responses.add(key)
            self.copy.record_response(found)
        return found

    def git_answer(self, repository: str, operation: str, arguments: tuple[str, ...]) -> GitAnswer | None:
        found = super().git_answer(repository, operation, arguments)
        if found is not None:
            self.copy.record_git(repository, found)
        return found
