"""The review: a second request grades the rules code cannot check, and code checks every citation it gives.
The model often leaves a field out where it means null or none, so those fields have defaults."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field

from illustrator.domain.case import Case
from illustrator.domain.frozen import Frozen
from illustrator.domain.plan import Cite, Plan, RuleId


REVIEWED_RULES = ("R1", "R3", "R4", "R6", "R8", "R9", "R10", "R11")
MEASURE = re.compile(r"\b\d+(?:[.,]\d+)?\s?(?:%|x\b|ms\b|s\b|seconds?\b|minutes?\b|times\b|[KMG]B\b)|\b\d+\.\d+\b")
CODE_SPAN = re.compile(r"`[^`]*`")

Verdict = Literal["yes", "no", "unsure"]


class ReviewCite(Frozen):
    kind: Literal["line", "source"]
    path: str | None = Field(default=None, description="For a line in the diff, the changed file's path, or null.")
    side: Literal["old", "new"] | None = Field(default=None, description="For a line in the diff, old or new, or null.")
    view: str | None = Field(default=None, description="For a line in a code view, the view's key, or null.")
    text: str | None = Field(default=None, description="For a line, its exact text, or null.")
    url: str | None = Field(default=None, description="For a source, its URL exactly as the case gives it, or null.")


class RuleAnswer(Frozen):
    rule: RuleId
    verdict: Verdict
    reason: str
    cites: tuple[ReviewCite, ...] = ()


class ReviewAnswers(Frozen):
    answers: tuple[RuleAnswer, ...]


class Finding(Frozen):
    rule: str
    verdict: Verdict
    reason: str


def cite_problem(cite: ReviewCite, case: Case) -> str | None:
    match cite.kind:
        case "line":
            if cite.text is None:
                return "cites a line with no text"
            return case.resolve(Cite(path=cite.path, side=cite.side, view=cite.view, text=cite.text))
        case "source":
            if cite.url not in case.source_urls():
                return f"cites {cite.url!r}, which is no source of this case"
            return None


def needs_citation(rule: str, plan: Plan) -> bool:
    """R3 rests on the lines of each hop, R8 on the event's sources, and R9 on a source only when the drawing says a
    number."""
    match rule:
        case "R3":
            return True
        case "R8":
            return any(scene.when == "after_call" for scene in plan.scenes)
        case "R9":
            return says_a_measure(plan)
        case _:
            return False


def prose(plan: Plan) -> tuple[str, ...]:
    """The plan's words that are not code: prose labels and details, and step text outside backticks."""
    texts = [text.words for part in plan.parts for text in (part.label, part.detail, part.after_call_detail) if text is not None and not text.code]
    steps = [CODE_SPAN.sub("", words) for scene in plan.scenes for step in scene.steps for words in (step.title, step.text)]
    return tuple(texts + steps + [plan.label])


def says_a_measure(plan: Plan) -> bool:
    return any(MEASURE.search(words) for words in prose(plan))


def finding(answer: RuleAnswer, plan: Plan, case: Case) -> Finding:
    problems = [problem for problem in (cite_problem(cite, case) for cite in answer.cites) if problem is not None]
    if problems:
        return Finding(rule=answer.rule, verdict="unsure", reason=f"{answer.reason} The review {problems[0]}.")
    if answer.verdict == "yes" and needs_citation(answer.rule, plan) and not answer.cites:
        return Finding(rule=answer.rule, verdict="unsure", reason=f"{answer.reason} The review cited nothing for it.")
    return Finding(rule=answer.rule, verdict=answer.verdict, reason=answer.reason)


def verify(answers: ReviewAnswers, plan: Plan, case: Case) -> tuple[Finding, ...]:
    """One finding per reviewed rule. A rule the review skipped, or answered on a citation that fails, is unsure."""
    by_rule = {answer.rule: answer for answer in answers.answers}
    findings = []
    for rule in REVIEWED_RULES:
        answer = by_rule.get(rule)
        if answer is None:
            findings.append(Finding(rule=rule, verdict="unsure", reason="The review gave no answer for this rule."))
        else:
            findings.append(finding(answer, plan, case))
    return tuple(findings)


def refusals(findings: tuple[Finding, ...]) -> tuple[str, ...]:
    return tuple(f"{item.rule}: {item.reason}" for item in findings if item.verdict == "no")
