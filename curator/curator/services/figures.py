"""The Curator dashboard's figures, counted from the store's results and written in the text format Prometheus reads.
Labels hold repository names and the names fixed here, and never anything a stranger wrote."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import assert_never, get_args

from pydantic import TypeAdapter

from curator.adapters.store import read_lines
from curator.domain.archive import Scanned
from curator.domain.corrections import LinkKind
from curator.domain.scan import Bug, ClosedLine, Outcome, Piece, Reason, RejectedOutcome, ReviewedPiece, ScannedLink, ScannedPull, SpokenPiece, StatedFix, StockedPiece
from curator.domain.steps import MATCHER_STEPS, STEPS, MatcherStep, Progress, Step, StepState, state_number
from curator.services.steps import latest_steps, read_progress

PIECE: TypeAdapter[StockedPiece] = TypeAdapter(StockedPiece)
COULD_NOT_RUN: frozenset[Reason | None] = frozenset({"no_tests", "environment", "time", "crash", "skipped"})
LINKED_SHARE = 90
RUN_SHARE = 10
LOST_SHARE = 33


@dataclass(frozen=True)
class Results:
    """What the store holds of one repository. An unfinished scan has only its steps and its progress."""

    repository: str
    steps: Mapping[Step, StepState]
    recorded_at: datetime | None
    progress: Progress | None
    pulls: tuple[ScannedPull, ...]
    closed: tuple[ClosedLine, ...]
    links: tuple[ScannedLink, ...]
    pieces: tuple[StockedPiece, ...]
    bugs: tuple[Bug, ...]
    archived: Scanned | None


@dataclass(frozen=True)
class Sample:
    labels: tuple[tuple[str, str], ...]
    value: float


def outcome_line(outcome: Outcome, reason: Reason | None) -> str:
    match outcome:
        case "piece":
            return "Kept: a test proves it"
        case "stated":
            return "Kept: its text names the bug"
        case "edits_no_function":
            return "Dropped: changes no function"
        case "no_small_edit":
            return "Dropped: over 60 lines"
        case "first_edit":
            return "Dropped: no earlier change"
        case "copied_fix":
            return "Dropped: copies another"
        case "cause_too_large":
            return "Dropped: cause over 60 lines"
        case "cause_shares_no_function":
            return "Dropped: cause is elsewhere"
        case "not_the_cause":
            return "Dropped: no change caused it"
        case "unproven":
            return f"Dropped: {unproven_line(reason)}"
        case _:
            assert_never(outcome)


def unproven_line(reason: Reason | None) -> str:
    match reason:
        case "no_tests":
            return "no test"
        case "new_interface":
            return "test needs the fix"
        case "passes_before_the_fix":
            return "test passes unfixed"
        case "fails_after_the_fix":
            return "test fails when fixed"
        case "flaky":
            return "test is unstable"
        case "environment":
            return "install failed"
        case "time":
            return "test ran too long"
        case "crash":
            return "test crashed"
        case "skipped":
            return "test is skipped"
        case "cannot_run" | None:
            return "test could not run"
        case _:
            assert_never(reason)


def closed_line(outcome: RejectedOutcome) -> str:
    match outcome:
        case "rejected":
            return "Kept: turned down"
        case "no_maintainer_answered":
            return "Dropped: nobody answered"
        case "edits_no_function":
            return "Dropped: changes no function"
        case "opened_by_a_bot":
            return "Dropped: opened by a bot"
        case "commits_missing":
            return "Dropped: commits are gone"
        case _:
            assert_never(outcome)


def piece_line(piece: StockedPiece) -> str:
    match piece:
        case Piece():
            return "Fix, proven by a test"
        case StatedFix():
            return "Fix, from the text"
        case ReviewedPiece():
            return "Review comment a test backs"
        case SpokenPiece():
            if piece.piece == "debate":
                return "Design debate"
            return "Rejected proposal"
        case _:
            assert_never(piece)


def link_line(kind: LinkKind) -> str:
    match kind:
        case "revert":
            return "4 Link: reverted"
        case "named":
            return "4 Link: named as cause"
        case "issue":
            return "4 Link: blamed in issue"
        case "mentioned":
            return "4 Link: mentioned"
        case "lines":
            return "4 Link: wrote those lines"
        case "function":
            return "4 Link: same function"
        case "search":
            return "4 Link: found by search"
        case _:
            assert_never(kind)


def step_name(step: Step) -> str:
    match step:
        case "admit":
            return "1 Admit"
        case "clone":
            return "2 Clone"
        case "list":
            return "3 List"
        case "link":
            return "4 Link"
        case "prove":
            return "5 Prove"
        case "archive":
            return "6 Archive"
        case "check":
            return "7 Check"
        case "delete":
            return "8 Delete"
        case _:
            assert_never(step)


def matcher_name(step: MatcherStep) -> str:
    match step:
        case "screen":
            return "1 Screen for worth"
        case "label":
            return "2 Label and compare"
        case "group":
            return "3 Group by concern"
        case "propose":
            return "4 Propose a journey"
        case "build":
            return "5 Build its cases"
        case "read":
            return "6 Read it fresh"
        case "send":
            return "7 Send a pull request"
        case "record":
            return "8 Record the verdict"
        case _:
            assert_never(step)


def states(folder: Path, archived: Scanned | None, finished: bool) -> dict[Step, StepState]:
    """Each step's state. A repository scanned before steps were recorded takes them from the results it left."""
    found: dict[Step, StepState] = {step: record.state for step, record in latest_steps(folder).items()}
    for step in STEPS:
        if step in found:
            continue
        if step in ("archive", "check"):
            found[step] = done_when(archived is not None)
        elif step == "delete":
            found[step] = deletion(archived)
        else:
            found[step] = done_when(finished)
    return found


def done_when(finished: bool) -> StepState:
    if finished:
        return "done"
    return "waiting"


def deletion(archived: Scanned | None) -> StepState:
    if archived is None:
        return "waiting"
    return "not_needed"


def read_results(repository: str, folder: Path, archive: Path) -> Results:
    archived = None
    if (archive / "scanned.json").is_file():
        archived = Scanned.model_validate_json((archive / "scanned.json").read_text())
    pulls = tuple(ScannedPull.model_validate_json(line) for line in read_lines(folder / "pulls.jsonl"))
    recorded = [record.at for record in latest_steps(folder).values()]
    if archived is not None:
        recorded.append(archived.checked_at)
    return Results(
        repository=repository,
        steps=states(folder, archived, bool(pulls)),
        recorded_at=max(recorded, default=None),
        progress=read_progress(folder),
        pulls=pulls,
        closed=tuple(ClosedLine.model_validate_json(line) for line in read_lines(folder / "closed.jsonl")),
        links=tuple(ScannedLink.model_validate_json(line) for line in read_lines(folder / "links.jsonl")),
        pieces=tuple(PIECE.validate_json(line) for line in read_lines(folder / "pieces.jsonl")),
        bugs=tuple(Bug.model_validate_json(line) for line in read_lines(folder / "bugs.jsonl")),
        archived=archived,
    )


def unfinished(results: Results) -> bool:
    """A scan that is running, or that stopped before it wrote its results."""
    return results.steps["prove"] in ("running", "stopped", "failed")


def finished(results: Results) -> bool:
    return bool(results.pulls) and not unfinished(results)


def merged_counts(results: Results) -> Counter[str]:
    """What became of each merged pull request, from the unfinished scan while there is one."""
    counts: Counter[str] = Counter()
    if finished(results):
        counts.update(outcome_line(pull.outcome, pull.reason) for pull in results.pulls)
    elif results.progress is not None:
        for tally in results.progress.tallies:
            counts[outcome_line(tally.outcome, tally.reason)] += tally.count
    return counts


def merged_lines() -> tuple[str, ...]:
    """Every line a merged pull request can end on, kept ones first."""
    settled = tuple(outcome_line(outcome, None) for outcome in get_args(Outcome) if outcome != "unproven")
    reasons = (*(reason for union in get_args(Reason) for reason in get_args(union)), None)
    unproven = tuple(outcome_line("unproven", reason) for reason in reasons)
    return tuple(sorted(dict.fromkeys((*settled, *unproven)), key=lambda line: not line.startswith("Kept")))


def closed_lines() -> tuple[str, ...]:
    return tuple(closed_line(outcome) for outcome in get_args(RejectedOutcome))


def ordered(repository: str, lines: Iterable[str], counts: Mapping[str, float]) -> tuple[Sample, ...]:
    """One sample for each line, numbered so the dashboard keeps their order."""
    return tuple(Sample((("repository", repository), ("order", f"{place:02d}"), ("line", line)), counts.get(line, 0)) for place, line in enumerate(lines, start=1))


def merged_samples(results: Results) -> tuple[Sample, ...]:
    if not finished(results) and results.progress is None:
        return ()
    return ordered(results.repository, merged_lines(), merged_counts(results))


def closed_samples(results: Results) -> tuple[Sample, ...]:
    if not finished(results):
        return ()
    return ordered(results.repository, closed_lines(), Counter(closed_line(line.outcome) for line in results.closed))


def piece_samples(results: Results) -> tuple[Sample, ...]:
    if not finished(results):
        return ()
    lines = ("Fix, proven by a test", "Fix, from the text", "Review comment a test backs", "Design debate", "Rejected proposal")
    return ordered(results.repository, lines, Counter(piece_line(piece) for piece in results.pieces))


def substep_samples(results: Results) -> tuple[Sample, ...]:
    """What the steps found. A scan keeps its links and pieces to its end, so a repository has these once it is done."""
    if not finished(results):
        return ()
    counts: Counter[str] = Counter(link_line(link.kind) for link in results.links if link.dropped is None)
    counts["3 List: merged"] = len(results.pulls)
    counts["3 List: not merged"] = len(results.closed)
    counts["5 Prove: by a test"] = sum(1 for piece in results.pieces if isinstance(piece, Piece))
    counts["5 Prove: by the text"] = sum(1 for piece in results.pieces if isinstance(piece, StatedFix))
    lines = ["3 List: merged", "3 List: not merged", *(link_line(kind) for kind in get_args(LinkKind)), "5 Prove: by a test", "5 Prove: by the text"]
    if results.archived is not None:
        counts["7 Check: pieces rebuilt"] = results.archived.pieces
        lines.append("7 Check: pieces rebuilt")
    return ordered(results.repository, lines, counts)


@dataclass(frozen=True)
class Limit:
    name: str
    value: float


def percent(part: int, whole: int) -> float:
    if whole == 0:
        return 0
    return round(100 * part / whole, 1)


def limits(results: Results, enough: int) -> tuple[Limit, ...]:
    """The limits of a finished scan. A fix is a pull request mapped to a bug, left out when nothing earlier touched its
    code, since there is then nothing to link."""
    outcomes = {pull.number: pull for pull in results.pulls}
    mapped = {fix.pull: fix for bug in results.bugs for fix in bug.fixes if outcomes[fix.pull].outcome != "first_edit"}
    linked = {link.later for link in results.links if link.dropped is None}
    looked = percent(sum(1 for number, fix in mapped.items() if number in linked or fix.earlier is not None), len(mapped))
    unproven = Counter(outcomes[number].reason for number in mapped if outcomes[number].outcome == "unproven")
    stuck = sum(count for reason, count in unproven.items() if reason in COULD_NOT_RUN) + sum(1 for number in mapped if outcomes[number].outcome == "stated")
    ran = percent(len(mapped) - stuck, len(mapped))
    lost = percent(max(unproven.values(), default=0), len(mapped))
    shown = sum(1 for bug in results.bugs if any(fix.earlier is not None for fix in bug.fixes))
    rebuilt = 0
    if results.archived is not None:
        rebuilt = results.archived.pieces
    return (
        Limit(f"Bugs to show, {enough} or more", shown),
        Limit(f"Fixes linked, {LINKED_SHARE}% or more", looked),
        Limit(f"Fixes tested, {RUN_SHARE}% or more", ran),
        Limit(f"Lost to one reason, {LOST_SHARE}% or less", lost),
        Limit("Pieces rebuilt, 100%", percent(rebuilt, len(results.pieces))),
    )


def limit_samples(results: Results, enough: int) -> tuple[Sample, ...]:
    if not finished(results):
        return ()
    found = limits(results, enough)
    return ordered(results.repository, (limit.name for limit in found), {limit.name: limit.value for limit in found})


def step_samples(results: Results) -> tuple[Sample, ...]:
    return tuple(Sample((("repository", results.repository), ("step", step_name(step))), state_number(results.steps[step])) for step in STEPS)


def progress_samples(results: Results) -> tuple[Sample, ...]:
    if not unfinished(results) or results.progress is None:
        return ()
    counted = (("settled", results.progress.settled), ("total", results.progress.total), ("stored_runs", results.progress.stored_runs))
    return tuple(Sample((("repository", results.repository), ("count", name)), value) for name, value in counted)


def recorded_samples(results: Results) -> tuple[Sample, ...]:
    if results.recorded_at is None:
        return ()
    return (Sample((("repository", results.repository),), results.recorded_at.timestamp()),)


def matcher_samples() -> tuple[Sample, ...]:
    return tuple(Sample((("step", matcher_name(step)),), state_number("not_built")) for step in MATCHER_STEPS)


def quoted(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def metric(name: str, about: str, samples: Iterable[Sample]) -> str:
    lines = [f"# HELP {name} {about}", f"# TYPE {name} gauge"]
    for sample in samples:
        labels = ",".join(f"{label}={quoted(value)}" for label, value in sample.labels)
        lines.append(f"{name}{{{labels}}} {sample.value}")
    return "\n".join(lines) + "\n"


def figures(every: tuple[Results, ...], enough: int) -> str:
    return "".join(
        (
            metric("curator_step", "The state of each scanner step, as a number the dashboard names.", (sample for one in every for sample in step_samples(one))),
            metric("curator_substep", "What each scanner step read or found.", (sample for one in every for sample in substep_samples(one))),
            metric("curator_merged", "Merged pull requests by what became of them.", (sample for one in every for sample in merged_samples(one))),
            metric("curator_unmerged", "Pull requests closed without merging by what became of them.", (sample for one in every for sample in closed_samples(one))),
            metric("curator_pieces", "Pieces kept, by kind.", (sample for one in every for sample in piece_samples(one))),
            metric("curator_limit", "The figure each limit is held against.", (sample for one in every for sample in limit_samples(one, enough))),
            metric("curator_progress", "An unfinished scan's settled and total pull requests, and the runs it stored.", (sample for one in every for sample in progress_samples(one))),
            metric("curator_recorded_timestamp_seconds", "When the repository last changed step.", (sample for one in every for sample in recorded_samples(one))),
            metric("curator_matcher_step", "The state of each step from a piece to a journey.", matcher_samples()),
        )
    )
