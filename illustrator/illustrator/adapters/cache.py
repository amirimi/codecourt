"""Model replies and run records, kept outside the repository. An unchanged request is never sent twice, so a rerun
costs nothing and writes the same files."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from illustrator.domain.outcome import Record
from illustrator.services.ports import Pending


@dataclass(frozen=True)
class CachedReply:
    output: str
    input_tokens: int
    output_tokens: int


def digest(*parts: str) -> str:
    hashed = hashlib.sha256()
    for part in parts:
        hashed.update(part.encode())
        hashed.update(b"\0")
    return hashed.hexdigest()


@dataclass(frozen=True)
class ResponseCache:
    folder: Path

    def path(self, key: str) -> Path:
        return self.folder / "replies" / f"{key}.json"

    def get(self, key: str) -> CachedReply | None:
        path = self.path(key)
        if not path.is_file():
            return None
        stored = json.loads(path.read_text())
        return CachedReply(output=stored["output"], input_tokens=stored["input_tokens"], output_tokens=stored["output_tokens"])

    def put(self, key: str, reply: CachedReply) -> None:
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"output": reply.output, "input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens}))


@dataclass(frozen=True)
class RunRecords:
    folder: Path

    def path(self, key: str) -> Path:
        return self.folder / "runs" / f"{key}.json"

    def save(self, record: Record) -> None:
        path = self.path(record.outcome.case)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(record.model_dump_json(indent=2))

    def get(self, key: str) -> Record | None:
        path = self.path(key)
        if not path.is_file():
            return None
        return Record.model_validate_json(path.read_text())

    def all(self) -> tuple[Record, ...]:
        folder = self.folder / "runs"
        if not folder.is_dir():
            return ()
        return tuple(Record.model_validate_json(path.read_text()) for path in sorted(folder.glob("*.json")))


@dataclass(frozen=True)
class PendingCases:
    """The cases waiting on a batch, one file each, removed once the case moves on."""

    folder: Path

    def path(self, case: str) -> Path:
        return self.folder / "batch" / f"{case}.json"

    def save(self, pending: Pending) -> None:
        path = self.path(pending.case)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(pending.model_dump_json(indent=2))

    def drop(self, case: str) -> None:
        self.path(case).unlink(missing_ok=True)

    def all(self) -> tuple[Pending, ...]:
        folder = self.folder / "batch"
        if not folder.is_dir():
            return ()
        return tuple(Pending.model_validate_json(path.read_text()) for path in sorted(folder.glob("*.json")))
