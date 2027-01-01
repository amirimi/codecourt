"""What an archive adds to a scan: the files each pull request changed, as they stood on both sides of it, and the record
that says the archive was checked."""

from __future__ import annotations

from datetime import datetime

from curator.domain.contracts import Frozen


class ArchivedFile(Frozen):
    """One changed file with the SHA-256 of its bytes on each side. None means the file did not exist there."""

    path: str
    before: str | None
    after: str | None


class ArchivedChange(Frozen):
    """One commit a piece rests on, the commit it is compared with, and every file that differs between them."""

    commit: str
    base: str
    files: tuple[ArchivedFile, ...]


class Scanned(Frozen):
    """Written once every piece has been rebuilt from the archive alone. A repository that has it is not scanned again."""

    repository: str
    head: str
    checked_at: datetime
    pulls: int
    pieces: int
    changes: int
