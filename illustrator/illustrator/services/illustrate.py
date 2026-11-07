"""One case from brief to drawing, inside the time guardian. The model plans, code checks the guardians and the
checked rules, a second request reviews the rest, and code draws the SVG. A plan gets one retry, only when 70 of the
case's 120 seconds remain."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from illustrator.domain.budget import PLAN_SECONDS, REVIEW_SECONDS, Deadline
from illustrator.domain.case import Case
from illustrator.domain.checks import check
from illustrator.domain.errors import ModelOutputInvalid, ModelRefused, ModelSilent, ModelTimedOut
from illustrator.domain.guardians import guard, guard_drawing
from illustrator.domain.outcome import Drawn, Dropped, Outcome, OutOfTime, Stage, Timing, Undrawn
from illustrator.domain.plan import Plan
from illustrator.domain.protocols import Planner, Reviewer, Usage
from illustrator.domain.review import Finding, refusals, verify
from illustrator.domain.rulebook import Rulebook
from illustrator.layout.draw import draw, fits
from illustrator.services.brief import plan_brief, review_brief


MAX_ATTEMPTS = 2


@dataclass
class Run:
    """The state of one case while it runs: its deadline, its attempts so far, what each stage took, and why the first
    attempt went back."""

    case: Case
    rulebook: Rulebook
    planner: Planner
    reviewer: Reviewer
    deadline: Deadline
    timings: list[Timing]
    attempt: int = 0
    sent_back: tuple[str, ...] = ()

    def record(self, stage: Stage, usage: Usage) -> None:
        self.timings.append(
            Timing(stage=stage, attempt=self.attempt, seconds=usage.seconds, input_tokens=usage.input_tokens, output_tokens=usage.output_tokens)
        )

    def out_of_time(self, stage: Stage, silent: bool) -> OutOfTime:
        return OutOfTime(case=self.case.key, stage=stage, silent=silent, timings=tuple(self.timings), sent_back=self.sent_back)

    def dropped(self, reasons: tuple[str, ...]) -> Dropped:
        return Dropped(case=self.case.key, reasons=reasons, timings=tuple(self.timings), sent_back=self.sent_back)

    def undrawn(self, rule: str, reason: str) -> Undrawn:
        return Undrawn(case=self.case.key, rule=rule, reason=reason, timings=tuple(self.timings), sent_back=self.sent_back)

    def drawn(self, plan: Plan, findings: tuple[Finding, ...], svg: str) -> Drawn:
        return Drawn(case=self.case.key, plan=plan, findings=findings, svg=svg, timings=tuple(self.timings), sent_back=self.sent_back)


class Retry(Exception):
    """The attempt failed a guardian, a check or the review, and these are the reasons to send back with the refused
    plan, or with no plan when the reply held none."""

    def __init__(self, reasons: tuple[str, ...], plan: Plan | None) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = reasons
        self.plan = plan


class Stop(Exception):
    """The case ends here with this outcome."""

    def __init__(self, outcome: Outcome) -> None:
        super().__init__(outcome.kind)
        self.outcome = outcome


def ask_for_plan(run: Run, feedback: tuple[str, ...], previous: Plan | None) -> Plan:
    seconds = run.deadline.allow(PLAN_SECONDS)
    if seconds <= 0:
        raise Stop(run.out_of_time("plan", silent=False))
    try:
        reply = run.planner.plan(plan_brief(run.case, run.rulebook, feedback, previous), seconds)
    except ModelTimedOut as timed_out:
        raise Stop(run.out_of_time("plan", silent=False)) from timed_out
    except ModelSilent as silent:
        raise Stop(run.out_of_time("plan", silent=True)) from silent
    except ModelRefused as refused:
        raise Stop(run.dropped((f"the model declined to plan: {refused}",))) from refused
    except ModelOutputInvalid as invalid:
        raise Retry((f"output: {invalid}",), None) from invalid
    run.record("plan", reply.usage)
    answer = reply.answer
    if answer.kind == "undrawn" and answer.undrawn is not None:
        raise Stop(run.undrawn(answer.undrawn.rule, answer.undrawn.reason))
    if answer.kind == "plan" and answer.plan is not None:
        return answer.plan
    raise Retry((f"output: kind {answer.kind} came without its {answer.kind}",), None)


def plan_failures(plan: Plan, case: Case) -> tuple[str, ...]:
    """The guardians first, then the checked rules and the layout's fit, so a check never sees an overdetailed plan."""
    breaches = guard(plan)
    if breaches:
        return breaches
    return check(plan, case) + fits(plan)


def drawing(run: Run, plan: Plan, findings: tuple[Finding, ...]) -> Drawn | Dropped:
    svg = draw(plan)
    breaches = guard_drawing(svg)
    if breaches:
        return run.dropped(breaches)
    return run.drawn(plan, findings, svg)


def check_plan(run: Run, plan: Plan) -> None:
    failures = plan_failures(plan, run.case)
    if failures:
        raise Retry(failures, plan)


def ask_for_review(run: Run, plan: Plan) -> tuple[Finding, ...]:
    seconds = run.deadline.allow(REVIEW_SECONDS)
    if seconds <= 0:
        raise Stop(run.out_of_time("review", silent=False))
    try:
        reply = run.reviewer.review(review_brief(run.case, run.rulebook, plan), seconds)
    except ModelTimedOut as timed_out:
        raise Stop(run.out_of_time("review", silent=False)) from timed_out
    except ModelSilent as silent:
        raise Stop(run.out_of_time("review", silent=True)) from silent
    except ModelRefused as refused:
        raise Stop(run.dropped((f"the model declined to review: {refused}",))) from refused
    except ModelOutputInvalid as invalid:
        raise Stop(run.dropped((f"the review's output: {invalid}",))) from invalid
    run.record("review", reply.usage)
    findings = verify(reply.answers, plan, run.case)
    noes = refusals(findings)
    if noes:
        raise Retry(noes, plan)
    return findings


def attempt(run: Run, feedback: tuple[str, ...], previous: Plan | None) -> Outcome:
    plan = ask_for_plan(run, feedback, previous)
    check_plan(run, plan)
    findings = ask_for_review(run, plan)
    return drawing(run, plan, findings)


def illustrate(case: Case, rulebook: Rulebook, planner: Planner, reviewer: Reviewer, clock: Callable[[], float]) -> Outcome:
    """Draw one case, or say why it stays undrawn, why it was dropped, or which stage ran out of time."""
    run = Run(case=case, rulebook=rulebook, planner=planner, reviewer=reviewer, deadline=Deadline.start(clock), timings=[])
    feedback: tuple[str, ...] = ()
    previous: Plan | None = None
    while True:
        run.attempt += 1
        try:
            return attempt(run, feedback, previous)
        except Stop as stop:
            return stop.outcome
        except Retry as retry:
            if run.attempt >= MAX_ATTEMPTS:
                return run.dropped(retry.reasons)
            if not run.deadline.can_retry():
                return run.dropped(retry.reasons + ("no time left for a retry",))
            run.sent_back = retry.reasons
            feedback = retry.reasons
            previous = retry.plan
