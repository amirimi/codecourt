"""The archive holds what rebuilding a scan reads and nothing else, and its check names whatever it cannot give back."""

from pathlib import Path

import pytest

from curator.adapters.archive_store import ARCHIVE_RUN, CopyingStore
from curator.adapters.git_objects import RecordingGit, ReplayGit
from curator.adapters.store import FileStore
from curator.commands.archive import delete_working_copies
from curator.commands.scan import archive_folder, refuse_scanned
from curator.commands.wiring import CommandStopped, full_clone_path
from curator.domain.archive import ArchivedChange
from curator.domain.dependencies import EnvironmentLock
from curator.domain.scan import Scan
from curator.services.archive import changes, rebuild_problems, sides
from tests.test_scan import BLAMED, HORIZON, PROFILE, PULLS, Landed, Prover, Suite, Talk, lined, scan

OUTCOMES = {"base": "passed", "ma": "failed", "mb": "failed", "mc": "passed"}


def rescan(store: FileStore) -> Scan:
    git = ReplayGit(store, PROFILE.repository)

    def over(landed: Landed) -> Prover:
        return Prover(git=git, profile=PROFILE, landed=landed, tests=Suite(OUTCOMES), repeats=2, inputs=24, tries=3, revisions=8)

    return scan(git, Talk(pulls=PULLS), PROFILE, HORIZON, over, lambda judged: None)


def replayed(store: FileStore) -> ReplayGit:
    return ReplayGit(store, PROFILE.repository)


def recorded(root: Path) -> FileStore:
    """A store that holds a finished scan, the files of its commits, and one answer neither of them reads."""
    store = FileStore(root)
    git = RecordingGit(live=lined(**BLAMED), store=store, repository=PROFILE.repository)

    def over(landed: Landed) -> Prover:
        return Prover(git=git, profile=PROFILE, landed=landed, tests=Suite(OUTCOMES), repeats=2, inputs=24, tries=3, revisions=8)

    changes(git, scan(git, Talk(pulls=PULLS), PROFILE, HORIZON, over, lambda judged: None))
    git.keep("blob", ("unread", "pkg/mod.py"), True, store.put_object(b"unread"))
    return store


def packed(tmp_path: Path) -> tuple[FileStore, Scan, tuple[ArchivedChange, ...]]:
    archive = FileStore(tmp_path / "archive")
    copying = CopyingStore(recorded(tmp_path / "store").root, copy=archive)
    found = rescan(copying)
    return FileStore(archive.root), found, changes(replayed(copying), found)


def test_the_archive_alone_gives_the_scan_and_every_changed_file_back(tmp_path):
    archive, found, kept = packed(tmp_path)
    assert [piece.piece for piece in found.pieces] == ["correction"]
    assert [change.commit for change in kept] == ["ma", "mc"]
    assert rebuild_problems(archive, found, kept, rescan, replayed) == ()


def test_the_archive_leaves_out_what_the_scan_never_reads(tmp_path):
    archive, _, _ = packed(tmp_path)
    assert archive.git_answer(PROFILE.repository, "blob", ("unread", "pkg/mod.py")) is None


def test_a_file_missing_from_the_archive_is_named_by_the_commit_that_needs_it(tmp_path):
    archive, found, kept = packed(tmp_path)
    lost = next(file.after for file in kept[1].files if file.path == "pkg/mod.py")
    assert lost is not None
    archive.object_path(lost).unlink()
    problems = rebuild_problems(FileStore(archive.root), found, kept, rescan, replayed)
    assert any(problem.startswith("mc:") for problem in problems)


def test_an_unproven_fix_keeps_its_files_and_those_of_each_linked_change():
    suite = Suite({"base": "passed", "ma": "passed", "mb": "passed", "mc": "passed"})
    git = lined(**BLAMED)

    def over(landed: Landed) -> Prover:
        return Prover(git=git, profile=PROFILE, landed=landed, tests=suite, repeats=2, inputs=24, tries=3, revisions=8)

    found = scan(git, Talk(pulls=PULLS), PROFILE, HORIZON, over, lambda judged: None)
    assert found.pulls[-1].outcome == "unproven"
    assert {side.commit for side in sides(found)} >= {"ma", "mc"}


def test_a_job_read_through_the_copying_store_lands_in_the_archive(tmp_path):
    source = FileStore(tmp_path / "store")
    source.commit_job("scan-1", "key", "{}")
    archive = FileStore(tmp_path / "archive")
    assert CopyingStore(source.root, copy=archive).find_job("key") == "{}"
    assert archive.job_path(ARCHIVE_RUN, "key").read_text() == "{}"


def test_a_repository_with_a_checked_archive_is_not_scanned_again(tmp_path):
    store = FileStore(tmp_path)
    refuse_scanned(store, PROFILE)
    folder = archive_folder(store, PROFILE)
    folder.mkdir(parents=True)
    (folder / "scanned.json").write_text("{}")
    with pytest.raises(CommandStopped, match="already scanned"):
        refuse_scanned(store, PROFILE)


def test_deleting_takes_the_clone_and_its_own_environments_and_leaves_the_rest(tmp_path):
    store, archive = FileStore(tmp_path / "store"), FileStore(tmp_path / "archive")
    lock = EnvironmentLock(id="env_mine", spec="spec", python="3.12", status="resolved", pins=(), dropped=(), detail="")
    archive.commit_job(ARCHIVE_RUN, "lock", lock.model_dump_json())
    archive.commit_job(ARCHIVE_RUN, "run", "[]")
    mine, other = store.root / "environments" / "env_mine", store.root / "environments" / "env_other"
    clone = full_clone_path(store, PROFILE.source)
    caches = {store.root / name for name in ("uv-cache", "go-modules", "go-modules-ready")}
    for folder in (mine, other, clone, *caches):
        folder.mkdir(parents=True)
    assert set(delete_working_copies(store, archive, PROFILE)) == {mine, clone, *caches}
    assert other.is_dir()
    assert not clone.exists()
