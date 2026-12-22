"""The illustrator's commands, run from the owner's shell inside a CodeCourt checkout."""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import date
from pathlib import Path

from illustrator.adapters.anthropic_model import AnthropicPlanner, AnthropicReviewer, Streamer, openrouter_client
from illustrator.adapters.cache import ResponseCache, RunRecords
from illustrator.adapters.forge import DockerFixtureCheck, Forge
from illustrator.adapters.repository import Repository, repository_root
from illustrator.services.commands import deliver, draft, pick, verdicts
from illustrator.services.report import stage_lines, status_line


KEY_VARIABLE = "OPEN_ROUTER_API_KEY"


def parser() -> argparse.ArgumentParser:
    commands = argparse.ArgumentParser(prog="illustrator", description="Draft CodeCourt case illustrations under the rulebook.")
    commands.add_argument("--repo", type=Path, default=Path.cwd(), help="A folder inside the CodeCourt checkout.")
    commands.add_argument("--cache", type=Path, default=Path.home() / ".cache" / "codecourt-illustrator", help="Where replies and run records live.")
    actions = commands.add_subparsers(dest="command", required=True)
    actions.add_parser("pick", help="List the cases that have no drawing and no open illustrator pull request.")
    drafting = actions.add_parser("draft", help="Draft the named cases into the working tree.")
    drafting.add_argument("cases", nargs="*", help="Case keys. With none, give --all.")
    drafting.add_argument("--all", action="store_true", help="Draft every case pick lists.")
    actions.add_parser("deliver", help="Check the fixtures, commit up to three drawn cases on a branch of their own and open one pull request.")
    actions.add_parser("status", help="Report every recorded run and the verdicts of closed pull requests.")
    return commands


def run_draft(arguments: argparse.Namespace, repository: Repository, forge: Forge, records: RunRecords) -> int:
    key = os.environ.get(KEY_VARIABLE, "")
    if not key:
        print(f"Set {KEY_VARIABLE} in your shell to draft.", file=sys.stderr)
        return 2
    keys = tuple(arguments.cases)
    if arguments.all:
        keys = pick(repository, forge)
    if not keys:
        print("Name the cases to draft, or give --all.", file=sys.stderr)
        return 2
    streamer = Streamer(client=openrouter_client(key), cache=ResponseCache(arguments.cache), clock=time.monotonic)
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
            print(deliver(repository, forge, DockerFixtureCheck(root), records, date.today()))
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
