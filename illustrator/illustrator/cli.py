"""The illustrator's commands, run from the owner's shell inside a CodeCourt checkout."""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import date
from pathlib import Path

from inference.claude_code import claude_installed
from inference.contracts import PlanLimited, SignInRefused

from illustrator.adapters.cache import ResponseCache, RunRecords
from illustrator.adapters.claude_model import ClaudeModel
from illustrator.adapters.forge import DockerFixtureCheck, Forge
from illustrator.adapters.policy import load_policy
from illustrator.adapters.repository import Repository, repository_root
from illustrator.services.commands import Drafted, deliver, draft, pick, verdicts
from illustrator.services.report import stage_lines, status_line


TOKEN_VARIABLE = "CLAUDE_CODE_OAUTH_TOKEN"
MODEL_LIMITED_EXIT = 75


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
    if not os.environ.get(TOKEN_VARIABLE):
        print(f"Set {TOKEN_VARIABLE} in your shell to draft. `claude setup-token` prints one.", file=sys.stderr)
        return 2
    if not claude_installed():
        print("Drafting runs the claude binary, and no absolute PATH entry holds one.", file=sys.stderr)
        return 2
    keys = tuple(arguments.cases)
    if arguments.all:
        keys = pick(repository, forge)
    if not keys:
        print("Name the cases to draft, or give --all.", file=sys.stderr)
        return 2
    model = ClaudeModel(policy=load_policy(), cache=ResponseCache(arguments.cache), clock=time.monotonic)
    drafted = draft(keys, repository, model, model, records, time.monotonic)
    for outcome in drafted.outcomes:
        record = records.get(outcome.case)
        if record is not None:
            print(status_line(record))
            print("\n".join(stage_lines(record)))
    return draft_exit(drafted)


def draft_exit(drafted: Drafted) -> int:
    match drafted.stopped:
        case None:
            return 0
        case PlanLimited() as limited:
            print(f"The model's usage limit is reached until {limited.reset_text()}. Run the same command then for the rest.", file=sys.stderr)
            return MODEL_LIMITED_EXIT
        case SignInRefused() as refused:
            print(f"Claude refused the sign-in: {refused}", file=sys.stderr)
            return 2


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
