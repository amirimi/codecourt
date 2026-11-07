"""The illustrator's commands, run from the owner's shell inside a LiCode checkout."""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date
from pathlib import Path

import anthropic

from illustrator.adapters.anthropic_model import AnthropicPlanner, AnthropicReviewer, Streamer
from illustrator.adapters.batches import AnthropicBatcher
from illustrator.adapters.cache import PendingCases, ResponseCache, RunRecords
from illustrator.adapters.forge import DockerFixtureCheck, Forge
from illustrator.adapters.repository import Repository, repository_root
from illustrator.services.batch import advance
from illustrator.services.commands import BRANCH_PREFIX, branch_for, deliver, draft, pick, verdicts
from illustrator.services.report import stage_lines, status_line


def parser() -> argparse.ArgumentParser:
    commands = argparse.ArgumentParser(prog="illustrator", description="Draft LiCode case illustrations under the rulebook.")
    commands.add_argument("--repo", type=Path, default=Path.cwd(), help="A folder inside the LiCode checkout.")
    commands.add_argument("--cache", type=Path, default=Path.home() / ".cache" / "licode-illustrator", help="Where replies and run records live.")
    actions = commands.add_subparsers(dest="command", required=True)
    actions.add_parser("pick", help="List the cases that have no drawing and no open illustrator pull request.")
    drafting = actions.add_parser("draft", help="Draft the named cases into the working tree.")
    drafting.add_argument("cases", nargs="*", help="Case keys. With none, give --all.")
    drafting.add_argument("--all", action="store_true", help="Draft every case pick lists.")
    drafting.add_argument("--batch", action="store_true", help="Go through the Batches API, one stage per run.")
    actions.add_parser("deliver", help="Check the fixtures, commit each drawn case and open one pull request.")
    actions.add_parser("status", help="Report every recorded run and the verdicts of closed pull requests.")
    return commands


def run_draft(arguments: argparse.Namespace, repository: Repository, forge: Forge, records: RunRecords) -> int:
    keys = tuple(arguments.cases)
    if arguments.all:
        keys = pick(repository, forge)
    if not keys and not arguments.batch:
        print("Name the cases to draft, or give --all.", file=sys.stderr)
        return 2
    if not forge.current_branch().startswith(BRANCH_PREFIX):
        forge.switch_to(branch_for(date.today()))
    if arguments.batch:
        lines = advance(keys, repository, AnthropicBatcher(anthropic.Anthropic()), PendingCases(arguments.cache), records, time.monotonic)
        print("\n".join(lines))
        return 0
    streamer = Streamer(client=anthropic.Anthropic(), cache=ResponseCache(arguments.cache), clock=time.monotonic)
    outcomes = draft(keys, repository, AnthropicPlanner(streamer), AnthropicReviewer(streamer), records, time.monotonic)
    for outcome in outcomes:
        record = records.get(outcome.case)
        if record is not None:
            print(status_line(record))
            print("\n".join(stage_lines(record)))
    return 0


def main(argv: list[str]) -> int:
    arguments = parser().parse_args(argv)
    root = repository_root(arguments.repo)
    repository = Repository(root)
    forge = Forge(root)
    records = RunRecords(arguments.cache)
    match arguments.command:
        case "pick":
            print("\n".join(pick(repository, forge)) or "Every case is drawn or waiting in a pull request.")
            return 0
        case "draft":
            return run_draft(arguments, repository, forge, records)
        case "deliver":
            print(deliver(repository, forge, DockerFixtureCheck(root), records))
            return 0
        case "status":
            runs = records.all()
            if not runs:
                print("No runs recorded yet.")
            for record in runs:
                print(status_line(record))
                print("\n".join(stage_lines(record)))
            print("\n".join(verdicts(forge, records)))
            return 0
    return 2
