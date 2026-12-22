"""What the illustrator says about its work: the pull request body and the status report."""

from __future__ import annotations

from illustrator.domain.outcome import Drawn, Dropped, OutOfTime, Outcome, Record, Timing, Undrawn
from illustrator.domain.review import Finding


def finding_line(item: Finding) -> str:
    return f"- **{item.rule}, {item.verdict}.** {item.reason}"


def tokens(outcome: Outcome) -> str:
    spent_in = sum(timing.input_tokens for timing in outcome.timings)
    spent_out = sum(timing.output_tokens for timing in outcome.timings)
    seconds = sum(timing.seconds for timing in outcome.timings)
    return f"{spent_in:,} input and {spent_out:,} output tokens in {seconds:.0f} seconds"


def drawn_section(record: Record, outcome: Drawn) -> str:
    unsure = [finding_line(item) for item in outcome.findings if item.verdict == "unsure"]
    sure = [finding_line(item) for item in outcome.findings if item.verdict != "unsure"]
    lines = [
        f"### `{outcome.case}`",
        "",
        f"A {outcome.plan.layout} of {len(outcome.plan.parts)} boxes, {len(outcome.plan.wires)} wires and "
        f"{sum(len(scene.steps) for scene in outcome.plan.scenes)} steps, under rulebook version {record.rulebook}. "
        f"It took {tokens(outcome)}.",
        "",
    ]
    if unsure:
        lines += ["Read these first, because the review was unsure:", "", *unsure, ""]
    lines += ["The review's other answers:", "", *sure, ""]
    return "\n".join(lines)


def pull_body(records: tuple[Record, ...]) -> str:
    sections = [drawn_section(record, record.outcome) for record in records if isinstance(record.outcome, Drawn)]
    checklist = (
        "Before merging, open each case on a local stack, step through every scene in both themes, follow every "
        "citation, and read every answer the review was unsure about."
    )
    return "\n".join(["## Drafted illustrations", "", checklist, "", *sections, "🤖 Drafted by the CodeCourt illustrator."])


def status_line(record: Record) -> str:
    outcome = record.outcome
    match outcome:
        case Drawn():
            return f"{outcome.case}: drawn, {tokens(outcome)}"
        case Undrawn():
            return f"{outcome.case}: undrawn under {outcome.rule}, {outcome.reason}"
        case Dropped():
            return f"{outcome.case}: dropped, {'; '.join(outcome.reasons)}"
        case OutOfTime():
            cause = "ran past its seconds"
            if outcome.silent:
                cause = "fell silent for 15 seconds"
            return f"{outcome.case}: out of time, the {outcome.stage} stage {cause}"


def timing_line(timing: Timing) -> str:
    return f"    {timing.stage} attempt {timing.attempt}: {timing.seconds:.1f} s, {timing.input_tokens:,} in, {timing.output_tokens:,} out"


def stage_lines(record: Record) -> tuple[str, ...]:
    """Each stage's seconds and tokens in order, with the reasons the first attempt went back between the attempts."""
    outcome = record.outcome
    first = [timing_line(timing) for timing in outcome.timings if timing.attempt == 1]
    later = [timing_line(timing) for timing in outcome.timings if timing.attempt > 1]
    if not outcome.sent_back:
        return tuple(first + later)
    return tuple(first + [f"    sent back: {'; '.join(outcome.sent_back)}"] + later)
