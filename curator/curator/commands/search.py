"""`curator search`: a profile's pairs of merged pull requests where the later one corrects the earlier, which
`curator run` then builds."""

from __future__ import annotations

import argparse
import time

import httpx

from curator.adapters.git_objects import RecordingGit, ReplayGit
from curator.adapters.http import LiveHttp, ReplayHttp, utc_now
from curator.adapters.store import FileStore, WriterLock
from curator.commands.wiring import CommandStopped, fetched_git, github_token, home, policy_and_profile, rest_over
from curator.domain.budget import BudgetExhausted, Meter
from curator.domain.policy import Policy
from curator.domain.profile import Profile, Source
from curator.services.fetch import GitHubPullTexts, PullsUnread, SourceDeferred
from curator.services.ports import Http
from curator.services.search import Searched, search


def search_meter(policy: Policy) -> Meter:
    limits = policy.budget.model_copy(update={"http_requests": policy.search.http_requests, "source_bytes": policy.search.source_bytes})
    return Meter(limits=limits, price=policy.price(), stopwatch=time.perf_counter)


def searched(store: FileStore, http: Http, token: str, git: ReplayGit | RecordingGit, policy: Policy, profile: Profile) -> Searched:
    """The profile's search, stopped with what to do when GitHub asks for a long wait, refuses the list, or the search
    reaches its request or byte cap. Pages already read stay in the store, so a rerun revalidates them by ETag."""
    texts = GitHubPullTexts(rest=rest_over(http, store, token), repository=profile.repository, meter=search_meter(policy))
    try:
        return search(git, texts, profile.source, profile.window.since)
    except SourceDeferred as deferred:
        raise CommandStopped(f"GitHub asks the search of {profile.repository} to wait until {deferred.retry_at}. Rerun it then.") from deferred
    except PullsUnread as unread:
        raise CommandStopped(f"GitHub did not list the pull requests of {profile.repository}: {unread}") from unread
    except BudgetExhausted as spent:
        raise CommandStopped(f"the search of {profile.repository} stopped because {spent}. Raise search in policy.yaml to read further.") from spent


def search_lines(source: Source, found: Searched) -> list[str]:
    lines: list[str] = []
    for link in found.links:
        issue = "-"
        if link.issue is not None:
            issue = f"#{link.issue}"
        lines.append(f"{source.repository}\tlink\t{link.kind}\t#{link.earlier}\t#{link.later}\t{issue}\t{link.evidence}")
    for pair in found.pairs:
        lines.append(f"{source.repository}\tpair\t{pair.link.kind}\t#{pair.link.earlier}\t#{pair.link.later}\t{pair.key}\t{pair.earlier_lines} and {pair.later_lines} lines")
    counts = (
        f"{found.pulls} merged pull requests, {found.on_branch} on {source.default_branch} since {found.horizon.isoformat()}, "
        f"{found.fixes} candidate fixes, {found.issues} issues read, {len(found.links)} links, {len(found.pairs)} pairs"
    )
    return [*lines, f"{source.repository}\t{counts}"]


def run_search(arguments: argparse.Namespace) -> int:
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    with WriterLock(store.root), httpx.Client(follow_redirects=False) as client:
        if arguments.replay:
            found = searched(store, ReplayHttp(store), "replay", ReplayGit(store, profile.repository), policy, profile)
        else:
            live = LiveHttp(store=store, client=client, clock=utc_now, pause=time.sleep)
            found = searched(store, live, github_token(), fetched_git(store, profile.source), policy, profile)
    print("\n".join(search_lines(profile.source, found)))
    return 0
