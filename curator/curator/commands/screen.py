"""`curator screen`: rank a repository worth adding by its small corrected pairs, from git alone."""

from __future__ import annotations

import argparse

from curator.adapters.store import FileStore, WriterLock
from curator.commands.wiring import git_over, home
from curator.domain.profile import Source
from curator.services.screen import Screen, screen


def screen_lines(source: Source, found: Screen) -> list[str]:
    lines = [f"{source.repository}\t{len(found.pairs)} small corrected pairs over {found.functions} functions"]
    for pair in found.pairs:
        lines.append(f"{pair.function}\t{pair.first[:8]}\t{pair.later[:8]}\t{pair.kind}\t{pair.first_lines} and {pair.later_lines} lines")
    return lines


def run_screen(arguments: argparse.Namespace) -> int:
    source = Source(repository=arguments.repository, default_branch=arguments.branch, package_roots=tuple(arguments.package_root), test_roots=tuple(arguments.test_root))
    store = FileStore(arguments.store or home())
    with WriterLock(store.root):
        found = screen(git_over(store, source, arguments.replay), source, arguments.since)
    print("\n".join(screen_lines(source, found)))
    return 0
