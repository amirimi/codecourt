"""The four commands: pick the cases to draw, draft them, deliver a pull request, and report what happened."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import yaml
from inference.contracts import PlanLimited, SignInRefused

from illustrator.domain.outcome import Drawn, Outcome, Record
from illustrator.domain.protocols import Planner, Reviewer
from illustrator.services.illustrate import illustrate
from illustrator.services.ports import CaseStore, FixtureCheck, Forge, Records
from illustrator.services.report import pull_body
from illustrator.services.write import DRAWING_FILE, illustration_block, written_case


BRANCH_PREFIX = "illustrator/"
CASES_PER_PULL = 3


@dataclass(frozen=True)
class Drafted:
    """The cases that ran, and what stopped the rest when the subscription would answer no more."""

    outcomes: tuple[Outcome, ...]
    stopped: PlanLimited | SignInRefused | None


def pick(store: CaseStore, forge: Forge) -> tuple[str, ...]:
    """Cases on main with no drawing and no open illustrator pull request, in Practice order."""
    waiting = forge.cases_in_open_pulls()
    return tuple(key for key in store.practice_order() if not store.read_case(key).illustrated and key not in waiting)


def branch_for(today: date, first: str) -> str:
    return f"{BRANCH_PREFIX}{today.isoformat()}-{first}"


def draft(keys: tuple[str, ...], store: CaseStore, planner: Planner, reviewer: Reviewer, records: Records, clock: Callable[[], float]) -> Drafted:
    """Illustrate each named case into the working tree. A drawn case is written, and every outcome is recorded. A usage
    limit or a refused sign-in ends the draft, and the case it met is left as it was."""
    rulebook = store.rulebook()
    outcomes: list[Outcome] = []
    for key in keys:
        case = store.read_case(key)
        if case.illustrated:
            continue
        try:
            outcome = illustrate(case, rulebook, planner, reviewer, clock)
        except (PlanLimited, SignInRefused) as stopped:
            return Drafted(outcomes=tuple(outcomes), stopped=stopped)
        if isinstance(outcome, Drawn):
            store.write_case(key, written_case(store.case_yaml(key), outcome.plan), outcome.svg)
        records.save(Record(rulebook=rulebook.version, outcome=outcome))
        outcomes.append(outcome)
    return Drafted(outcomes=tuple(outcomes), stopped=None)


def drawn_and_changed(store: CaseStore, forge: Forge, records: Records) -> tuple[Record, ...]:
    changed = set(forge.changed_cases())
    ready: list[Record] = []
    for key in store.practice_order():
        record = records.get(key)
        if key in changed and record is not None and isinstance(record.outcome, Drawn):
            ready.append(record)
    return tuple(ready[:CASES_PER_PULL])


def deliver(store: CaseStore, forge: Forge, check: FixtureCheck, records: Records, today: date) -> str:
    """Check the fixtures as CodeCourt does, then commit up to three drawn cases, each on its own, on a branch of their own
    from the latest main, and open one pull request. The working tree returns to the branch it started on, holding the
    drafts still to deliver."""
    ready = drawn_and_changed(store, forge, records)
    if not ready:
        return "Nothing to deliver: no drawn case has changes in the working tree."
    passed, output = check.run()
    if not passed:
        return f"The fixture check refused the drafts, so nothing was committed.\n{output}"
    started = forge.current_branch()
    branch = branch_for(today, ready[0].outcome.case)
    forge.start_branch(branch)
    try:
        for record in ready:
            key = record.outcome.case
            forge.commit_case(key, f"illustrate({key}): draft the drawing\n\nDrafted by the illustrator under rulebook version {record.rulebook}.")
        forge.push(branch)
        keys = ", ".join(record.outcome.case for record in ready)
        return forge.open_pull(branch, f"Illustrations: {keys}", pull_body(ready))
    finally:
        forge.switch_to(started)


def edits(outcome: Drawn, svg_on_main: str, case_on_main: str | None) -> tuple[str, ...]:
    """What the owner changed before merging: the drawing, the scenes, or both."""
    changed: list[str] = []
    if svg_on_main != outcome.svg:
        changed.append("the drawing")
    drafted = yaml.safe_load(illustration_block(outcome.plan))["illustration"]
    if case_on_main is None or yaml.safe_load(case_on_main).get("illustration") != drafted:
        changed.append("the scenes")
    return tuple(changed)


def verdict(record: Record, forge: Forge) -> str:
    outcome = record.outcome
    if not isinstance(outcome, Drawn):
        return "not drawn"
    folder = f"app/fixtures/cases/{outcome.case}"
    svg_on_main = forge.text_on_main(f"{folder}/{DRAWING_FILE}")
    if svg_on_main is None:
        return "dropped"
    changed = edits(outcome, svg_on_main, forge.text_on_main(f"{folder}/case.yaml"))
    if not changed:
        return "kept"
    return f"edited {' and '.join(changed)}"


def verdicts(forge: Forge, records: Records) -> tuple[str, ...]:
    forge.fetch_main()
    lines: list[str] = []
    for pull in forge.closed_pulls():
        for key in pull.cases:
            record = records.get(key)
            if record is not None:
                lines.append(f"#{pull.number} {key}: {verdict(record, forge)}")
    return tuple(lines)
