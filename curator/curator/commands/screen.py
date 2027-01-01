"""`curator screen`: each piece of an archived repository dropped by the rules that need no model, or left for the Worth
judge, and any one piece printed as the page a judge reads."""

from __future__ import annotations

import argparse
from collections import Counter

from curator.adapters.git_objects import ReplayGit
from curator.adapters.http import ReplayHttp
from curator.adapters.store import FileStore, WriterLock
from curator.commands.scan import archive_folder, scan_folder, write_lines
from curator.commands.search import search_meter
from curator.commands.wiring import CommandStopped, home, policy_and_profile, rest_over
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.domain.scan import StockedPiece
from curator.domain.screening import CODE_DROPS, Screened, piece_key
from curator.services.evidence import Evidence
from curator.services.fetch import GitHubPullTexts
from curator.services.figures import read_results
from curator.services.pages import page
from curator.services.scan import by_pull
from curator.services.screen import screened


def evidence_of(archive: FileStore, policy: Policy, profile: Profile) -> tuple[tuple[StockedPiece, ...], Evidence]:
    """An archived repository's pieces with everything the archive holds about them."""
    results = read_results(profile.repository, scan_folder(archive, profile), archive.root)
    if results.archived is None:
        raise CommandStopped(f"{profile.repository} has no archive at {archive.root}. Scan and archive it first.")
    texts = GitHubPullTexts(rest=rest_over(ReplayHttp(archive), archive, "replay"), repository=profile.repository, meter=search_meter(policy))
    since = policy.scan.since
    evidence = Evidence(
        source=profile.source,
        head=results.archived.head,
        pulls={pull.number: pull for pull in texts.closed_pulls()},
        discussion=by_pull(texts.discussion(since), lambda comment: comment.pull),
        remarks=by_pull(texts.line_comments(since), lambda remark: remark.comment.pull),
        bugs=results.bugs,
        texts=texts,
        git=ReplayGit(archive, profile.repository),
    )
    return results.pieces, evidence


def shown(pieces: tuple[StockedPiece, ...], key: str, evidence: Evidence) -> str:
    found = next((piece for piece in pieces if piece_key(piece) == key), None)
    if found is None:
        raise CommandStopped(f"{evidence.source.repository} has no piece {key}. Its screen.jsonl lists every piece by key.")
    return page(found, evidence)


def screen_lines(repository: str, found: tuple[Screened, ...]) -> list[str]:
    dropped = Counter(line.dropped for line in found)
    waiting = Counter(line.kind for line in found if line.dropped is None)
    return [
        f"{repository}\t{len(found)} pieces, {dropped[None]} left for the Worth judge",
        *(f"{repository}\tdropped\t{reason}\t{dropped[reason]}" for reason in CODE_DROPS if dropped[reason]),
        *(f"{repository}\tleft\t{kind}\t{count}" for kind, count in waiting.most_common()),
    ]


def run_screen(arguments: argparse.Namespace) -> int:
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    archive = FileStore(archive_folder(store, profile))
    with WriterLock(store.root):
        pieces, evidence = evidence_of(archive, policy, profile)
        if arguments.show is not None:
            print(shown(pieces, arguments.show, evidence))
            return 0
        found = screened(pieces, evidence)
        write_lines(scan_folder(store, profile) / "screen.jsonl", found)
    print("\n".join(screen_lines(profile.repository, found)))
    return 0
