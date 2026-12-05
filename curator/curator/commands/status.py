"""`curator status`: the funnel and one line per run, or one run in full, and `--bar`."""

from __future__ import annotations

import argparse

from curator.adapters.store import FileStore
from curator.commands.records import current_hashes
from curator.commands.wiring import CommandStopped, home
from curator.domain.bar import bar
from curator.services.eval import eval_lines
from curator.services.funnel import status_lines, trace_lines
from curator.services.runs import bar_lines, manifest_lines


def run_bar(store: FileStore) -> int:
    policy_sha256, prompts_sha256 = current_hashes()
    lines = bar(store.eval_reports(), store.manifests(), policy_sha256, prompts_sha256)
    print("\n".join(bar_lines(lines)))
    if all(line.met for line in lines):
        return 0
    return 1


def run_status(arguments: argparse.Namespace) -> int:
    store = FileStore(arguments.store or home())
    if arguments.bar:
        return run_bar(store)
    manifests = store.manifests()
    evals = store.eval_reports()
    if arguments.run is not None:
        manifests = tuple(manifest for manifest in manifests if manifest.id == arguments.run)
        evals = tuple(report for report in evals if report.id == arguments.run)
        if not manifests and not evals:
            raise CommandStopped(f"the store at {store.root} holds no run or eval {arguments.run}")
        lines = [line for manifest in manifests for line in (*manifest_lines(manifest), *trace_lines(manifest))]
        lines += [line for report in evals for line in eval_lines(report)]
        print("\n".join(lines))
        return 0
    print("\n".join(status_lines(manifests, evals)))
    return 0
