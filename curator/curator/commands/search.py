"""`curator search`: a repository's pairs of merged pull requests where the later one corrects the earlier. A profile's
pairs are what `curator run` builds, and a repository with no profile yet is searched to see whether one is worth
writing."""

from __future__ import annotations

import argparse
import time
from datetime import date

import httpx

from curator.adapters.git_objects import RecordingGit, ReplayGit
from curator.adapters.http import LiveHttp, ReplayHttp, utc_now
from curator.adapters.package_data import policy_file, profile_file
from curator.adapters.store import FileStore, WriterLock
from curator.commands.wiring import CommandStopped, fetched_git, github_token, home, rest_over
from curator.domain.budget import BudgetExhausted, Meter
from curator.domain.families import REGISTRY
from curator.domain.policy import Policy, load_policy
from curator.domain.profile import Profile, Source, load_profile
from curator.services.fetch import GitHubPullTexts, PullsUnread, SourceDeferred
from curator.services.ports import Http
from curator.services.search import Searched, search


def search_meter(policy: Policy) -> Meter:
    limits = policy.budget.model_copy(update={"http_requests": policy.search.http_requests, "source_bytes": policy.search.source_bytes})
    return Meter(limits=limits, price=policy.price(), stopwatch=time.perf_counter)


def searched(store: FileStore, http: Http, token: str, git: ReplayGit | RecordingGit, policy: Policy, source: Source, horizon: date) -> Searched:
    """The repository's search, stopped with what to do when GitHub asks for a long wait, refuses the list, or the search
    reaches its request or byte cap. Pages already read stay in the store, so a rerun revalidates them by ETag."""
    texts = GitHubPullTexts(rest=rest_over(http, store, token), repository=source.repository, meter=search_meter(policy))
    try:
        return search(git, texts, source, horizon)
    except SourceDeferred as deferred:
        raise CommandStopped(f"GitHub asks the search of {source.repository} to wait until {deferred.retry_at}. Rerun it then.") from deferred
    except PullsUnread as unread:
        raise CommandStopped(f"GitHub did not list the pull requests of {source.repository}: {unread}") from unread
    except BudgetExhausted as spent:
        raise CommandStopped(f"the search of {source.repository} stopped because {spent}. Raise search in policy.yaml to read further.") from spent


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


def searched_source(arguments: argparse.Namespace, profile: Profile | None) -> tuple[Source, date]:
    """What to search: the profile's repository from its window, or a repository with no profile yet, named by flags."""
    if profile is not None:
        if arguments.repository is not None:
            raise CommandStopped("Name a profile or a repository, not both.")
        return profile.source, profile.window.since
    if arguments.repository is None or arguments.branch is None or not arguments.package_root or arguments.since is None:
        raise CommandStopped("Name a profile, or a repository with --branch, --package-root and --since.")
    source = Source(repository=arguments.repository, default_branch=arguments.branch, package_roots=tuple(arguments.package_root), test_roots=tuple(arguments.test_root), language=arguments.language)
    return source, arguments.since


def run_search(arguments: argparse.Namespace) -> int:
    policy = load_policy(policy_file(), REGISTRY)
    profile = None
    if arguments.profile is not None:
        profile = load_profile(profile_file(arguments.profile))
    source, horizon = searched_source(arguments, profile)
    store = FileStore(arguments.store or home())
    with WriterLock(store.root), httpx.Client(follow_redirects=False) as client:
        if arguments.replay:
            found = searched(store, ReplayHttp(store), "replay", ReplayGit(store, source.repository), policy, source, horizon)
        else:
            live = LiveHttp(store=store, client=client, clock=utc_now, pause=time.sleep)
            found = searched(store, live, github_token(), fetched_git(store, source), policy, source, horizon)
    print("\n".join(search_lines(source, found)))
    return 0
