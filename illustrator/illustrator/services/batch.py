"""Drafting through the Batches API, at half the standard rate. Each run collects the batches that have ended,
judges every reply exactly as an interactive draft does, and sends the next stage of every case in one new batch.
The Batches API decides when a request runs, so a batched case has no 120-second deadline, but the illustrator's own
work on it must finish within 5 seconds."""

from __future__ import annotations

from collections.abc import Callable

from pydantic import ValidationError

from illustrator.domain.budget import BATCH_WORK_SECONDS, Deadline
from illustrator.domain.case import Case
from illustrator.domain.outcome import Drawn, Dropped, Outcome, Record, Timing, Undrawn
from illustrator.domain.plan import Plan, PlanAnswer
from illustrator.domain.review import ReviewAnswers
from illustrator.domain.rulebook import Rulebook
from illustrator.services.brief import plan_brief, review_brief
from illustrator.services.illustrate import MAX_ATTEMPTS, finished, plan_failures, review_findings
from illustrator.services.ports import BatchItem, BatchResult, Batcher, CaseStore, Pending, PendingStore, Records, custom_id
from illustrator.services.write import written_case


Next = Pending | Outcome


def timing(stage: str, attempt: int, result: BatchResult) -> Timing:
    match stage:
        case "plan":
            return Timing(stage="plan", attempt=attempt, seconds=0.0, input_tokens=result.input_tokens, output_tokens=result.output_tokens)
        case _:
            return Timing(stage="review", attempt=attempt, seconds=0.0, input_tokens=result.input_tokens, output_tokens=result.output_tokens)


def retry_or_drop(state: Pending, reasons: tuple[str, ...], timings: tuple[Timing, ...]) -> Next:
    if state.attempt >= MAX_ATTEMPTS:
        return Dropped(case=state.case, reasons=reasons, timings=timings)
    return Pending(case=state.case, stage="plan", attempt=state.attempt + 1, feedback=reasons, batch="", plan=None, timings=timings)


def settle_plan(state: Pending, result: BatchResult, case: Case) -> Next:
    timings = state.timings + (timing("plan", state.attempt, result),)
    if result.text is None:
        return Dropped(case=state.case, reasons=(f"the plan request failed: {result.problem}",), timings=timings)
    try:
        answer = PlanAnswer.model_validate_json(result.text)
    except ValidationError as invalid:
        return retry_or_drop(state, (f"output: the reply broke its schema: {invalid.errors()[0]['msg']}",), timings)
    if answer.kind == "undrawn" and answer.undrawn is not None:
        return Undrawn(case=state.case, rule=answer.undrawn.rule, reason=answer.undrawn.reason, timings=timings)
    if answer.plan is None:
        return retry_or_drop(state, ("output: the reply held no plan",), timings)
    failures = plan_failures(answer.plan, case)
    if failures:
        return retry_or_drop(state, failures, timings)
    return Pending(case=state.case, stage="review", attempt=state.attempt, feedback=(), batch="", plan=answer.plan, timings=timings)


def settle_review(state: Pending, result: BatchResult, case: Case, plan: Plan) -> Next:
    timings = state.timings + (timing("review", state.attempt, result),)
    if result.text is None:
        return Dropped(case=state.case, reasons=(f"the review request failed: {result.problem}",), timings=timings)
    try:
        answers = ReviewAnswers.model_validate_json(result.text)
    except ValidationError as invalid:
        return Dropped(case=state.case, reasons=(f"the review's output broke its schema: {invalid.errors()[0]['msg']}",), timings=timings)
    findings, noes = review_findings(answers, plan, case)
    if noes:
        return retry_or_drop(state, noes, timings)
    return finished(case, plan, findings, timings)


def settle(state: Pending, result: BatchResult, case: Case) -> Next:
    if state.stage == "review" and state.plan is not None:
        return settle_review(state, result, case, state.plan)
    return settle_plan(state, result, case)


def item_for(state: Pending, case: Case, rulebook: Rulebook) -> BatchItem:
    identifier = custom_id(state.case, state.stage, state.attempt)
    if state.stage == "review" and state.plan is not None:
        return BatchItem(custom_id=identifier, plan=None, review=review_brief(case, rulebook, state.plan))
    return BatchItem(custom_id=identifier, plan=plan_brief(case, rulebook, state.feedback), review=None)


def finish(outcome: Outcome, store: CaseStore, records: Records, rulebook: Rulebook) -> None:
    if isinstance(outcome, Drawn):
        store.write_case(outcome.case, written_case(store.case_yaml(outcome.case), outcome.plan), outcome.svg)
    records.save(Record(rulebook=rulebook.version, outcome=outcome))


def collected(states: tuple[Pending, ...], batcher: Batcher) -> dict[str, dict[str, BatchResult] | None]:
    return {batch: batcher.collect(batch) for batch in {state.batch for state in states}}


def advance(keys: tuple[str, ...], store: CaseStore, batcher: Batcher, pending: PendingStore, records: Records, clock: Callable[[], float]) -> tuple[str, ...]:
    """One batched run: settle every ended batch, start the named cases, and send every next stage in one batch."""
    rulebook = store.rulebook()
    report: list[str] = []
    waiting: list[Pending] = []
    states = pending.all()
    results = collected(states, batcher)
    for state in states:
        ended = results[state.batch]
        if ended is None:
            report.append(f"{state.case}: the {state.stage} batch is still running")
            continue
        work = Deadline(clock=clock, started=clock(), total=BATCH_WORK_SECONDS)
        case = store.read_case(state.case)
        result = ended.get(state.custom_id, BatchResult(text=None, problem="the batch returned nothing for it", input_tokens=0, output_tokens=0))
        step = settle(state, result, case)
        if work.remaining() < 0:
            step = Dropped(case=state.case, reasons=("the illustrator's own work on it passed 5 seconds",), timings=state.timings)
        pending.drop(state.case)
        if isinstance(step, Pending):
            waiting.append(step)
            report.append(f"{state.case}: the {state.stage} came back, and the {step.stage} goes in the next batch")
        else:
            finish(step, store, records, rulebook)
            report.append(f"{state.case}: {step.kind}")
    busy = {state.case for state in states}
    for key in keys:
        if key not in busy and not store.read_case(key).illustrated:
            waiting.append(Pending(case=key, stage="plan", attempt=1, feedback=(), batch="", plan=None, timings=()))
            report.append(f"{key}: its plan goes in the next batch")
    if waiting:
        batch = batcher.submit(tuple(item_for(state, store.read_case(state.case), rulebook) for state in waiting))
        for state in waiting:
            pending.save(state.model_copy(update={"batch": batch}))
        report.append(f"Sent {len(waiting)} requests in batch {batch}. Run draft --batch again once it ends.")
    return tuple(report)
