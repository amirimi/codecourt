"""What a fix's own tests prove about an earlier change (docs/curator.md, "The scan").

A test of the fix decides when it fails at the fix's parent and passes at the fix. It is then run on either side of an
earlier change. The change broke the behaviour when the test passed before it and failed after it, and left it
unsolved when the test failed on both sides. A test that cannot call what it tests says nothing about the behaviour,
since the revision has no such interface yet, so a pull request that only adds one is no fix."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, assert_never

from curator.domain.contracts import Observation
from curator.domain.observed import signature_error
from curator.domain.table import BUILD_FAILURE, own_import_failure

State = Literal["pass", "fail", "absent", "unstable", "unknown"]
Verdict = Literal["reverted", "broke", "incomplete", "unproven", "not_the_cause"]
Unshown = Literal["no_tests", "flaky", "cannot_run", "new_interface", "fails_after_the_fix", "passes_before_the_fix"]
Obstacle = Literal["environment", "time", "crash", "skipped"]

VERDICT_ORDER: tuple[Verdict, ...] = ("reverted", "broke", "incomplete", "unproven", "not_the_cause")
MISSING_VALUE = "'NoneType' object has no attribute"
SKIPPED = "Skipped"
NO_ENVIRONMENT = "the environment did not"
MISSING_FROM_MODULE = re.compile(r"module '(?P<root>[^'.]+)[^']*'.* has no attribute")
GONE: tuple[State, ...] = ("fail", "absent")


@dataclass(frozen=True)
class Cells:
    """How one test ran before and after the earlier change, and before and after the later one."""

    before: State
    after: State
    parent: State
    fixed: State


def lacks_what_it_tests(observation: Observation) -> bool:
    """An attribute missing from None is a wrong value the code produced, and any other missing name is an interface
    the revision does not have."""
    if observation.exception == "AttributeError" and MISSING_VALUE in (observation.detail or ""):
        return False
    return signature_error(observation)


def own_module_lacks(observation: Observation, packages: frozenset[str]) -> bool:
    """Whether a test stopped in its setup because a module of the project's own has no such name yet."""
    if observation.exception != "AttributeError":
        return False
    found = MISSING_FROM_MODULE.search(observation.detail or "")
    return found is not None and found.group("root") in packages


def obstacle(observation: Observation) -> Obstacle:
    """What kept a test from saying anything: a package or fixture its environment lacks, its time limit, a run that
    ended with no report, or the test skipping itself."""
    if observation.exception == SKIPPED:
        return "skipped"
    if observation.outcome == "timeout":
        return "time"
    if observation.outcome == "harness_error" and NO_ENVIRONMENT not in (observation.detail or ""):
        return "crash"
    return "environment"


def state_of(observation: Observation, repeats: int, packages: frozenset[str]) -> State:
    if observation.outcome == "errored" and observation.exception == BUILD_FAILURE:
        return "absent"
    if observation.outcome in ("failed", "errored") and own_import_failure(observation, packages):
        return "absent"
    if observation.outcome == "errored" and own_module_lacks(observation, packages):
        return "absent"
    match observation.outcome:
        case "passed" | "failed":
            if observation.repeats < repeats:
                return "unstable"
            if observation.outcome == "passed":
                return "pass"
            if lacks_what_it_tests(observation):
                return "absent"
            return "fail"
        case "value" | "raised" | "absent" | "unharnessable" | "harness_error" | "timeout" | "errored":
            return "unknown"
        case other:
            assert_never(other)


def decides(parent: State, fixed: State) -> bool:
    return parent == "fail" and fixed == "pass"


def fix_unshown(rows: tuple[tuple[State, State], ...]) -> Unshown | None:
    """Why no test shows the fix, each row being one test at the fix's parent and at the fix, or None when one does."""
    if not rows:
        return "no_tests"
    if any(decides(parent, fixed) for parent, fixed in rows):
        return None
    states = {state for row in rows for state in row}
    if "unstable" in states:
        return "flaky"
    if "unknown" in states:
        return "cannot_run"
    if any(parent == "absent" and fixed == "pass" for parent, fixed in rows):
        return "new_interface"
    if any(fixed != "pass" for _, fixed in rows):
        return "fails_after_the_fix"
    return "passes_before_the_fix"


def verdict(before: State, after: State) -> Verdict:
    """What one deciding test says of an earlier change."""
    match after:
        case "pass" | "absent":
            return "not_the_cause"
        case "unknown" | "unstable":
            return "unproven"
        case "fail":
            pass
        case other:
            assert_never(other)
    match before:
        case "pass":
            return "broke"
        case "fail" | "absent":
            return "incomplete"
        case "unknown" | "unstable":
            return "unproven"
        case unread:
            assert_never(unread)


def decides_revert(cells: Cells) -> bool:
    """Whether one of the earlier change's own tests passed only while the change stood."""
    return cells.before in GONE and cells.after == "pass" and cells.parent == "pass" and cells.fixed in GONE


def proved(verdicts: tuple[Verdict, ...]) -> Verdict:
    assert verdicts, "a pair is judged by at least one deciding test"
    return min(verdicts, key=VERDICT_ORDER.index)
