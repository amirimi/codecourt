"""`curator archive`: a scanned repository packed into a store of its own, checked by rebuilding the scan from that store
alone, and then, when asked, its clone and test environments deleted."""

from __future__ import annotations

import argparse
import shutil
from collections.abc import Iterator
from pathlib import Path

from pydantic import ValidationError

from curator.adapters.archive_store import ARCHIVE_RUN, CopyingStore
from curator.adapters.git_objects import ReplayGit
from curator.adapters.go_sandbox import delete_build_volumes, module_folders
from curator.adapters.http import utc_now
from curator.adapters.store import FileStore, WriterLock, write_atomically
from curator.commands.scan import archive_folder, replay_scan, scan_folder, step_log, write_lines, write_scan
from curator.commands.wiring import CommandStopped, full_clone_path, home, pinned_git, policy_and_profile
from curator.domain.archive import ArchivedChange, Scanned
from curator.domain.dependencies import EnvironmentLock
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.domain.scan import Scan
from curator.services.archive import changes, rebuild_problems
from curator.services.ports import ReplayMiss
from curator.services.steps import StepLog

ATTEMPTS = 2


def rescanned(store: FileStore, policy: Policy, profile: Profile) -> Scan:
    return replay_scan(store, policy, profile, ARCHIVE_RUN, lambda settled: None)


def pack(store: FileStore, folder: Path, policy: Policy, profile: Profile) -> tuple[Scan, tuple[ArchivedChange, ...]]:
    """Every answer the scan and its pieces rest on, copied into `folder`. The files of each commit are read from the
    clone first, since a scan reads only those its links and tests need."""
    copying = CopyingStore(store.root, copy=FileStore(folder))
    found = rescanned(copying, policy, profile)
    changes(pinned_git(store, profile.source), found)
    kept = changes(ReplayGit(CopyingStore(store.root, copy=FileStore(folder)), profile.repository), found)
    write_scan(scan_folder(FileStore(folder), profile), found)
    write_lines(folder / "changes.jsonl", kept)
    return found, kept


def packed(store: FileStore, folder: Path, policy: Policy, profile: Profile, log: StepLog) -> tuple[Scan, tuple[ArchivedChange, ...]]:
    """An archive in `folder` that gives the whole scan back, packed a second time when the first does not."""
    problems: tuple[str, ...] = ()
    for _ in range(ATTEMPTS):
        shutil.rmtree(folder, ignore_errors=True)
        with log.step("archive", (ReplayMiss, KeyboardInterrupt)):
            found, kept = pack(store, folder, policy, profile)
        with log.step("check", (KeyboardInterrupt,)):
            problems = rebuild_problems(FileStore(folder), found, kept, lambda archive: rescanned(archive, policy, profile), lambda archive: ReplayGit(archive, profile.repository))
        if not problems:
            return found, kept
    log.record("failed", ("check",))
    listed = "\n".join(problems)
    raise CommandStopped(f"the archive of {profile.repository} cannot give its scan back, so the clone stays:\n{listed}")


def locks(archive: FileStore) -> Iterator[EnvironmentLock]:
    for path in sorted((archive.root / "runs" / ARCHIVE_RUN / "jobs").glob("*.json")):
        try:
            yield EnvironmentLock.model_validate_json(path.read_text())
        except ValidationError:
            continue


def delete_working_copies(store: FileStore, archive: FileStore, profile: Profile) -> tuple[Path, ...]:
    """Deletes the repository's clone, the environments its tests ran in, and the packages and modules they came from."""
    environments = (store.root / "environments" / lock.id for lock in locks(archive))
    found = (full_clone_path(store, profile.source), *dict.fromkeys(environments), store.root / "uv-cache", *module_folders(store.root))
    deleted = tuple(path for path in found if path.is_dir())
    for path in deleted:
        shutil.rmtree(path)
    return deleted


def run_archive(arguments: argparse.Namespace) -> int:
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    folder = archive_folder(store, profile)
    working = folder.with_name(f".{folder.name}.packing")
    log = step_log(store, profile, ARCHIVE_RUN)
    with WriterLock(store.root):
        try:
            found, kept = packed(store, working, policy, profile, log)
        except ReplayMiss as missing:
            raise CommandStopped(f"the store holds no finished scan of {profile.repository}: {missing}") from missing
        record = Scanned(repository=profile.repository, head=found.head, checked_at=utc_now(), pulls=len(found.pulls) + len(found.closed), pieces=len(found.pieces), changes=len(kept))
        write_atomically(working / "scanned.json", record.model_dump_json().encode())
        shutil.rmtree(folder, ignore_errors=True)
        working.rename(folder)
        print(f"{profile.repository}\tarchived\t{record.pieces} pieces and {record.changes} changes rebuilt from {folder}")
        if not arguments.delete_clone:
            log.record("not_needed", ("delete",))
            return 0
        with log.step("delete", (KeyboardInterrupt,)):
            if profile.language == "go":
                delete_build_volumes()
            for path in delete_working_copies(store, FileStore(folder), profile):
                print(f"{profile.repository}\tdeleted\t{path}")
    return 0
