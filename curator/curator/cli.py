"""The curator's command line: arguments and dispatch. Each command's body is in `curator.commands`."""

from __future__ import annotations

import argparse
import signal
import sys
from datetime import date
from pathlib import Path
from types import FrameType
from typing import get_args

from inference.contracts import SignInRefused

from curator.adapters.codecourt_contract import ContractRefused
from curator.adapters.codecourt_environment import EnvironmentFailed
from curator.adapters.git_objects import GitFailed
from curator.commands.archive import run_archive
from curator.commands.build import run_build, run_profile
from curator.commands.deliver import run_deliver
from curator.commands.evals import run_eval_command
from curator.commands.figures import run_figures
from curator.commands.label import run_label
from curator.commands.lineage import run_lineage, run_table
from curator.commands.reference import run_record_reference
from curator.commands.replay import run_replay
from curator.commands.scan import run_scan
from curator.commands.screen import run_screen
from curator.commands.search import run_search
from curator.commands.status import run_status
from curator.commands.wiring import HOME_VARIABLE, CommandStopped
from curator.commands.worth import run_judge, run_measure
from curator.domain.contracts import Subscription

INTERRUPTED = 130


def via_argument(command: argparse.ArgumentParser) -> None:
    command.add_argument("--via", choices=get_args(Subscription), default="claude-code", help="The subscription live requests use: Claude through the claude binary, with CLAUDE_CODE_OAUTH_TOKEN from `claude setup-token`.")


def codecourt_argument(command: argparse.ArgumentParser) -> None:
    command.add_argument("--codecourt", type=Path, required=True, help="The CodeCourt checkout whose case contract the cases are rendered and checked by.")


def parser() -> argparse.ArgumentParser:
    commands = argparse.ArgumentParser(prog="curator", description="Reconstruct episodes from public history and render them as CodeCourt cases.")
    commands.add_argument("--store", type=Path, default=None, help=f"The store directory. Defaults to ${HOME_VARIABLE}.")
    actions = commands.add_subparsers(dest="command", required=True)
    building = actions.add_parser("build", help="Build every behaviour change of one function that has a consequence, and write the cases that pass into a fixture tree.")
    building.add_argument("profile")
    building.add_argument("function", help="The function as path::qualified.name, as `curator lineage` prints it, or a pair as `curator search` prints it.")
    building.add_argument("--tree", type=Path, required=True, help="The fixture directory the cases are written into.")
    building.add_argument("--live", action="store_true", help="Read GitHub, run Docker and call the model. Without it the build is answered from the store alone.")
    building.add_argument("--spend", type=float, default=3.0, help="The most US dollars the model may cost.")
    via_argument(building)
    codecourt_argument(building)
    running = actions.add_parser("run", help="The development run: search a profile's corrected pairs, then table and build them until the model money is spent.")
    running.add_argument("profile")
    running.add_argument("--tree", type=Path, required=True, help="The fixture directory the cases are written into.")
    running.add_argument("--spend", type=float, default=3.0, help="The most US dollars the model may cost across the run.")
    via_argument(running)
    codecourt_argument(running)
    ranking = actions.add_parser("lineage", help="Rank a profile's functions by the interest of their history, from git alone.")
    ranking.add_argument("profile")
    ranking.add_argument("--path", action="append", default=[], help="Read only this file. Repeat for more.")
    ranking.add_argument("--limit", type=int, default=25)
    ranking.add_argument("--replay", action="store_true", help="Answer from the store alone.")
    searching = actions.add_parser("search", help="Find a profile's pairs of merged pull requests where the later one fixes or reverts the earlier, kept when both are small and the fix is tested.")
    searching.add_argument("profile", nargs="?", default=None, help="The profile to search. Leave it out to search a repository with no profile, named by the flags below.")
    searching.add_argument("--repository", default=None, help="A repository with no profile, as owner/name.")
    searching.add_argument("--branch", default=None, help="That repository's default branch.")
    searching.add_argument("--package-root", action="append", default=[], help="A directory holding its package's code. Repeat for more.")
    searching.add_argument("--test-root", action="append", default=[], help="A directory holding its tests. Repeat for more.")
    searching.add_argument("--language", choices=("python", "go"), default="python", help="That repository's language.")
    searching.add_argument("--since", type=date.fromisoformat, default=None, help="The first day an earlier pull request may be merged, as YYYY-MM-DD.")
    searching.add_argument("--replay", action="store_true", help="Answer from the store alone: no network.")
    scanning = actions.add_parser("scan", help="Settle every pull request of a profile's repository since policy.yaml's date, and keep each fix whose own tests prove which earlier change it corrects.")
    scanning.add_argument("profile")
    scanning.add_argument("--replay", action="store_true", help="Answer from the store alone: no network and no Docker.")
    archiving = actions.add_parser("archive", help="Pack a scanned repository into an archive and check that the archive alone gives the whole scan back.")
    archiving.add_argument("profile")
    archiving.add_argument("--delete-clone", action="store_true", help="Then delete its clone, its test environments and the shared package cache.")
    screening = actions.add_parser("screen", help="Drop the pieces of an archived repository that teach nothing, by the rules that need no model.")
    screening.add_argument("profile")
    screening.add_argument("--show", default=None, metavar="PIECE", help="Print this piece's page and change nothing.")
    actions.add_parser("label", help="Serve a page on this machine where the owner labels their share of the gold set, and save each answer to labels.txt.")
    measuring = actions.add_parser("measure", help="Ask the Worth judge about every gold piece and check its answers against the bar in policy.yaml.")
    via_argument(measuring)
    judging = actions.add_parser("judge", help="Ask the qualified Worth judge about each piece the screen left.")
    judging.add_argument("profile")
    via_argument(judging)
    actions.add_parser("figures", help="Count the store's results into the file the Curator dashboard is drawn from.")
    delivering = actions.add_parser("deliver", help="Open one pull request with the built challenges not yet delivered, for the owner to merge, edit or close.")
    delivering.add_argument("--tree", type=Path, required=True, help="The fixture directory builds wrote the cases into.")
    via_argument(delivering)
    codecourt_argument(delivering)
    tabling = actions.add_parser("table", help="Observe one function's behaviour table and the consequence of each change.")
    tabling.add_argument("profile")
    tabling.add_argument("function", help="The function as path::qualified.name, as `curator lineage` prints it, or a pair as `curator search` prints it.")
    tabling.add_argument("--replay", action="store_true", help="Answer from the store alone: no network and no Docker.")
    codecourt_argument(tabling)
    replaying = actions.add_parser("replay", help="Rebuild a recorded build from the store alone and check that it writes the same cases byte for byte.")
    replaying.add_argument("run", help="The run's id, as `curator status` prints it.")
    codecourt_argument(replaying)
    status = actions.add_parser("status", help="Print every recorded run and eval: its spend, its hashes, and what became of each candidate.")
    status.add_argument("run", nargs="?", default=None, help="Print this run or eval alone.")
    status.add_argument("--bar", action="store_true", help="Check every line of the bar from the run records, and exit 1 when one is not met.")
    evaluating = actions.add_parser("eval", help="Rebuild a recorded build several times, each from its own copy of the store, and compare the builds.")
    evaluating.add_argument("run", nargs="?", default=None, help="The recorded build to rebuild, or with --against the later eval.")
    evaluating.add_argument("--runs", type=int, default=3, help="How many builds to make.")
    evaluating.add_argument("--spend", type=float, default=None, help="The most US dollars the model may cost across the builds, split equally between them.")
    evaluating.add_argument("--live", action="store_true", help="Call the model afresh. Without it every build replays the recorded replies at no cost.")
    evaluating.add_argument("--complete", default=None, metavar="EVAL", help="Rebuild only this eval's incomplete builds, at a new --spend.")
    evaluating.add_argument("--against", default=None, metavar="EARLIER", help="Set this earlier eval beside the later one, field by field.")
    evaluating.add_argument("--reports", type=Path, default=Path("evals"), help="The folder the report is also written into as JSON, `curator/evals/` when run from `curator/`.")
    evaluating.add_argument("--codecourt", type=Path, default=None, help="The CodeCourt checkout the builds render and check cases by.")
    via_argument(evaluating)
    recording = actions.add_parser("record", help="Record a frozen build for the offline suite.").add_subparsers(dest="recorded", required=True)
    reference = recording.add_parser("reference", help="Build the reference live into the store, reusing every reply it already holds.")
    reference.add_argument("--spend", type=float, default=1.0, help="The most US dollars the model may cost.")
    via_argument(reference)
    codecourt_argument(reference)
    return commands


def main(argv: list[str]) -> int:
    arguments = parser().parse_args(argv)
    try:
        match arguments.command:
            case "build":
                return run_build(arguments)
            case "run":
                return run_profile(arguments)
            case "lineage":
                return run_lineage(arguments)
            case "table":
                return run_table(arguments)
            case "search":
                return run_search(arguments)
            case "scan":
                return run_scan(arguments)
            case "archive":
                return run_archive(arguments)
            case "screen":
                return run_screen(arguments)
            case "label":
                return run_label(arguments)
            case "measure":
                return run_measure(arguments)
            case "judge":
                return run_judge(arguments)
            case "figures":
                return run_figures(arguments)
            case "deliver":
                return run_deliver(arguments)
            case "replay":
                return run_replay(arguments)
            case "status":
                return run_status(arguments)
            case "record":
                return run_record_reference(arguments)
            case "eval":
                return run_eval_command(arguments)
            case other:
                raise CommandStopped(f"unknown command {other}")
    except (CommandStopped, ContractRefused, EnvironmentFailed, GitFailed, SignInRefused) as stopped:
        print(stopped, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("The curator was asked to stop.", file=sys.stderr)
        return INTERRUPTED


def interrupt(number: int, frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def entry() -> None:
    """Runs one command. Systemd ends a service with a signal and would call a scan it cut short finished, so that signal
    stops the command as Ctrl-C does, with a code of its own."""
    signal.signal(signal.SIGTERM, interrupt)
    sys.exit(main(sys.argv[1:]))
