"""Records the upstream blobs the acceptance tests of validation, the adapter and write read, through `RecordingGit`
over a blobless clone of psf/requests. Run from `curator/`; the offline suite replays them and never rewrites them.

    uv run python -m tests.golden.record_blobs <clone> <codecourt checkout>

The blobs are those of each hand-written Requests case's files at the revisions its `case.yaml` record names, and
those of the hand-built redirect pair at the revisions section 15 of docs/curator.md lists.
"""

from __future__ import annotations

import sys
from pathlib import Path

from curator.adapters.git_objects import LiveGit, RecordingGit
from curator.adapters.codecourt_contract import open_checkout
from curator.adapters.store import FileStore
from tests.golden.blobs import (
    BLOBS_STORE,
    PAIR_BLOBS,
    REPOSITORY,
    REQUESTS_CASES,
    case_blobs,
)


def record(clone: Path, codecourt: Path) -> None:
    cases = open_checkout(codecourt).fixtures() / "cases"
    git = RecordingGit(live=LiveGit(clone), store=FileStore(BLOBS_STORE), repository=REPOSITORY)
    wanted = list(PAIR_BLOBS)
    for case in REQUESTS_CASES:
        wanted.extend(case_blobs(cases, case))
    for commit, path in dict.fromkeys(wanted):
        data = git.blob(commit, path)
        assert data is not None, f"{path} is absent at {commit}"


if __name__ == "__main__":
    record(Path(sys.argv[1]), Path(sys.argv[2]))
