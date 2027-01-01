"""`curator scan`: every pull request of a profile's repository since a date, with the earlier change each fix corrects
where its own tests prove one. Each question git and the sandbox answer stays in the store, so a stopped scan resumes."""

from __future__ import annotations

import argparse
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import assert_never

import httpx

from curator.adapters.git_objects import RecordingGit, ReplayGit
from curator.adapters.http import LiveHttp, ReplayHttp, utc_now
from curator.adapters.store import FileStore, WriterLock, write_atomically
from curator.commands.search import search_meter
from curator.commands.wiring import CommandStopped, fetched_git, github_token, home, policy_and_profile, rest_over, suite_tools
from curator.domain.budget import BudgetExhausted, Meter, no_time
from curator.domain.contracts import Frozen
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.domain.scan import OUTCOME_ORDER, Piece, ReviewedPiece, Scan, SpokenPiece, StatedFix, StockedPiece
from curator.services.fetch import GitHubPullTexts, PullsUnread, SourceDeferred
from curator.services.linking import Landed
from curator.services.ports import Http
from curator.services.proving import Prover
from curator.services.scan import Judged, scan
from curator.services.tests_tier import second_tier


def prover_for(store: FileStore, policy: Policy, profile: Profile, git: ReplayGit | RecordingGit, replay: bool, run_id: str) -> Callable[[Landed], Prover]:
    stopwatch: Callable[[], float] = time.perf_counter
    if replay:
        stopwatch = no_time
    limits = policy.budget.model_copy(update={"tests_sandbox_seconds": policy.scan.sandbox_seconds})
    meter = Meter(limits=limits, price=policy.price(), stopwatch=stopwatch)
    tier = second_tier(suite_tools(store, run_id, policy, profile, not replay), git, profile, policy, meter)
    assert tier is not None, "a scan runs the project's own tests"

    def over(landed: Landed) -> Prover:
        return Prover(git=git, profile=profile, landed=landed, tests=tier, repeats=policy.tests_sandbox.repeats, inputs=policy.scan.tests, tries=policy.scan.links, revisions=policy.scan.revisions)

    return over


def scanned(store: FileStore, http: Http, token: str, git: ReplayGit | RecordingGit, policy: Policy, profile: Profile, since: date, prover: Callable[[Landed], Prover]) -> Scan:
    texts = GitHubPullTexts(rest=rest_over(http, store, token), repository=profile.repository, meter=search_meter(policy))
    try:
        return scan(git, texts, profile, since, prover, report_judged)
    except SourceDeferred as deferred:
        raise CommandStopped(f"GitHub asks the scan of {profile.repository} to wait until {deferred.retry_at}. Rerun it then.") from deferred
    except PullsUnread as unread:
        raise CommandStopped(f"GitHub did not list the pull requests of {profile.repository}: {unread}") from unread
    except BudgetExhausted as spent:
        raise CommandStopped(f"the scan of {profile.repository} stopped because {spent}. Rerun it to go on from there.") from spent


def report_judged(judged: Judged) -> None:
    """Each fix whose tests ran, as it is settled, on the error stream."""
    if judged.pull.outcome in ("edits_no_function", "no_small_edit", "first_edit", "copied_fix"):
        return
    print(f"#{judged.pull.number}\t{judged.pull.outcome}\t{judged.pull.reason or '-'}\t{judged.pull.title}", file=sys.stderr, flush=True)


def scan_folder(store: FileStore, profile: Profile) -> Path:
    return store.root / "scans" / profile.source.key


def archive_folder(store: FileStore, profile: Profile) -> Path:
    return store.root / "archive" / profile.source.key


def refuse_scanned(store: FileStore, profile: Profile) -> None:
    folder = archive_folder(store, profile)
    if (folder / "scanned.json").is_file():
        raise CommandStopped(f"{profile.repository} is already scanned and archived at {folder}. --replay rebuilds its results from the store.")


def write_lines(path: Path, records: Iterable[Frozen]) -> None:
    write_atomically(path, "".join(f"{record.model_dump_json()}\n" for record in records).encode())


def write_scan(folder: Path, found: Scan) -> None:
    write_lines(folder / "pulls.jsonl", found.pulls)
    write_lines(folder / "closed.jsonl", found.closed)
    write_lines(folder / "links.jsonl", found.links)
    write_lines(folder / "pieces.jsonl", found.pieces)
    write_lines(folder / "bugs.jsonl", found.bugs)


def piece_label(piece: StockedPiece) -> str:
    match piece:
        case Piece():
            return f"{piece.result} by {piece.kind}"
        case StatedFix():
            return f"stated by {piece.kind}"
        case ReviewedPiece() | SpokenPiece():
            return piece.piece
        case _:
            assert_never(piece)


def scan_lines(found: Scan) -> list[str]:
    outcomes = Counter(pull.outcome for pull in found.pulls)
    reasons = Counter(pull.reason for pull in found.pulls if pull.reason is not None)
    closed = Counter(line.outcome for line in found.closed)
    made = Counter(piece_label(piece) for piece in found.pieces)
    lines = [f"{found.repository}\t{len(found.pulls)} merged pull requests since {found.since.isoformat()}, {len(found.closed)} closed without merging, {len(found.links)} links, {len(found.pieces)} pieces"]
    lines.extend(f"{found.repository}\toutcome\t{outcome}\t{outcomes[outcome]}" for outcome in OUTCOME_ORDER if outcomes[outcome])
    lines.extend(f"{found.repository}\tunproven\t{reason}\t{count}" for reason, count in reasons.most_common())
    lines.extend(f"{found.repository}\tclosed\t{outcome}\t{count}" for outcome, count in closed.most_common())
    lines.extend(f"{found.repository}\tpieces\t{label}\t{count}" for label, count in made.most_common())
    paired = sum(1 for bug in found.bugs if any(fix.earlier is not None for fix in bug.fixes))
    lines.append(f"{found.repository}\tbugs\t{len(found.bugs)} mapped, {paired} with an earlier change")
    return lines


def run_scan(arguments: argparse.Namespace) -> int:
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    run_id = f"scan-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}"
    with WriterLock(store.root), httpx.Client(follow_redirects=False) as client:
        if arguments.replay:
            git: ReplayGit | RecordingGit = ReplayGit(store, profile.repository)
            http: Http = ReplayHttp(store)
            token = "replay"
        else:
            refuse_scanned(store, profile)
            git = fetched_git(store, profile.source)
            http = LiveHttp(store=store, client=client, clock=utc_now, pause=time.sleep)
            token = github_token()
        prover = prover_for(store, policy, profile, git, arguments.replay, run_id)
        found = scanned(store, http, token, git, policy, profile, policy.scan.since, prover)
        write_scan(scan_folder(store, profile), found)
    print("\n".join(scan_lines(found)))
    return 0
