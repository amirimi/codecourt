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
from curator.commands.figures import write_figures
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
from curator.services.scan import Settled, scan
from curator.services.steps import StepLog
from curator.services.tests_tier import second_tier

STOPPED = (CommandStopped, KeyboardInterrupt)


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


def scanned(store: FileStore, http: Http, token: str, git: ReplayGit | RecordingGit, policy: Policy, profile: Profile, since: date, prover: Callable[[Landed], Prover], report: Callable[[Settled], None]) -> Scan:
    texts = GitHubPullTexts(rest=rest_over(http, store, token), repository=profile.repository, meter=search_meter(policy))
    try:
        return scan(git, texts, profile, since, prover, report)
    except SourceDeferred as deferred:
        raise CommandStopped(f"GitHub asks the scan of {profile.repository} to wait until {deferred.retry_at}. Rerun it then.") from deferred
    except PullsUnread as unread:
        raise CommandStopped(f"GitHub did not list the pull requests of {profile.repository}: {unread}") from unread
    except BudgetExhausted as spent:
        raise CommandStopped(f"the scan of {profile.repository} stopped because {spent}. Rerun it to go on from there.") from spent


def report_judged(settled: Settled) -> None:
    """Each fix whose tests ran, as it is settled, on the error stream."""
    judged = settled.judged
    if judged.pull.outcome in ("edits_no_function", "no_small_edit", "first_edit", "copied_fix"):
        return
    print(f"#{judged.pull.number}\t{judged.pull.outcome}\t{judged.pull.reason or '-'}\t{judged.pull.title}", file=sys.stderr, flush=True)


def scan_folder(store: FileStore, profile: Profile) -> Path:
    return store.root / "scans" / profile.source.key


def archive_folder(store: FileStore, profile: Profile) -> Path:
    return store.root / "archive" / profile.source.key


def step_log(store: FileStore, profile: Profile, run_id: str) -> StepLog:
    jobs = store.root / "runs" / run_id / "jobs"
    return StepLog(folder=scan_folder(store, profile), now=utc_now, stored_runs=lambda: sum(1 for _ in jobs.glob("*.json")), changed=lambda: write_figures(store))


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


def replay_scan(store: FileStore, policy: Policy, profile: Profile, run_id: str, report: Callable[[Settled], None]) -> Scan:
    """The scan rebuilt from the store alone."""
    git = ReplayGit(store, profile.repository)
    return scanned(store, ReplayHttp(store), "replay", git, policy, profile, policy.scan.since, prover_for(store, policy, profile, git, True, run_id), report)


def live_scan(store: FileStore, policy: Policy, profile: Profile, run_id: str) -> Scan:
    """The scan read live, with each step recorded as it starts and ends."""
    log = step_log(store, profile, run_id)
    log.record("done", ("admit",))
    log.record("waiting", ("archive", "check", "delete"))
    with log.step("clone", STOPPED):
        git = fetched_git(store, profile.source)

    def report(settled: Settled) -> None:
        report_judged(settled)
        log.report(settled)

    with httpx.Client(follow_redirects=False) as client, log.step("list", STOPPED):
        http = LiveHttp(store=store, client=client, clock=utc_now, pause=time.sleep)
        found = scanned(store, http, github_token(), git, policy, profile, policy.scan.since, prover_for(store, policy, profile, git, False, run_id), report)
        write_scan(scan_folder(store, profile), found)
    log.record("done", ("list", "link", "prove"))
    return found


def run_scan(arguments: argparse.Namespace) -> int:
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    run_id = f"scan-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}"
    with WriterLock(store.root):
        if arguments.replay:
            found = replay_scan(store, policy, profile, run_id, report_judged)
            write_scan(scan_folder(store, profile), found)
            write_figures(store)
        else:
            refuse_scanned(store, profile)
            found = live_scan(store, policy, profile, run_id)
    print("\n".join(scan_lines(found)))
    return 0
