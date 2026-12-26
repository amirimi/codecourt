from dataclasses import dataclass, field

import pytest
from inference.contracts import RequestFailed

from illustrator.domain.outcome import Record
from illustrator.domain.plan import PlanAnswer, Text, Undrawn
from illustrator.domain.protocols import PlanBrief, PlanReply, ReviewBrief, ReviewReply, Usage
from illustrator.domain.review import REVIEWED_RULES, ReviewAnswers, ReviewCite, RuleAnswer, says_a_measure
from illustrator.services.illustrate import illustrate
from illustrator.services.report import stage_lines
from tests.conftest import recorded_plan


@dataclass
class Clock:
    now: float = 0.0

    def __call__(self) -> float:
        return self.now


def usage(seconds: float) -> Usage:
    return Usage(input_tokens=20_000, output_tokens=3_000, seconds=seconds)


def yes_to_everything() -> ReviewAnswers:
    cites = {
        "R3": (ReviewCite(kind="line", path=None, side=None, view="urllib3", text="context.load_cert_chain(certfile, keyfile)", url=None),),
        "R8": (ReviewCite(kind="source", path=None, side=None, view=None, text=None, url="https://github.com/psf/requests/issues/6726"),),
    }
    return ReviewAnswers(answers=tuple(RuleAnswer(rule=rule, verdict="yes", reason="Holds.", cites=cites.get(rule, ())) for rule in REVIEWED_RULES))


@dataclass
class Model:
    """A stub planner and reviewer. Each entry is an answer, or an exception to raise, and each takes its seconds."""

    clock: Clock
    plans: list
    reviews: list = field(default_factory=lambda: [yes_to_everything()])
    plan_seconds: float = 20.0
    review_seconds: float = 10.0
    plan_briefs: list[PlanBrief] = field(default_factory=list)
    review_briefs: list[ReviewBrief] = field(default_factory=list)
    allowed: list[float] = field(default_factory=list)

    def plan(self, brief: PlanBrief, seconds: float) -> PlanReply:
        self.plan_briefs.append(brief)
        self.allowed.append(seconds)
        self.clock.now += self.plan_seconds
        answer = self.plans.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return PlanReply(answer=answer, usage=usage(self.plan_seconds))

    def review(self, brief: ReviewBrief, seconds: float) -> ReviewReply:
        self.review_briefs.append(brief)
        self.allowed.append(seconds)
        self.clock.now += self.review_seconds
        answer = self.reviews.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return ReviewReply(answers=answer, usage=usage(self.review_seconds))


def planned(plan=None) -> PlanAnswer:
    return PlanAnswer(kind="plan", plan=plan or recorded_plan("shared-ssl-context"), undrawn=None)


def overdetailed() -> PlanAnswer:
    plan = recorded_plan("shared-ssl-context")
    first = plan.parts[0].model_copy(update={"label": Text(words="x" * 40, code=False)})
    return planned(plan.model_copy(update={"parts": (first,) + plan.parts[1:]}))


def run(repository, model: Model):
    return illustrate(repository.read_case("shared-ssl-context"), repository.rulebook(), model, model, model.clock)


def test_a_plan_that_passes_every_check_and_the_review_is_drawn(repository):
    clock = Clock()
    outcome = run(repository, Model(clock=clock, plans=[planned()]))
    assert outcome.kind == "drawn"
    assert outcome.svg.startswith("<svg")
    assert [timing.stage for timing in outcome.timings] == ["plan", "review"]
    assert all(finding.verdict == "yes" for finding in outcome.findings)


def test_each_stage_is_allowed_its_own_cap(repository):
    model = Model(clock=Clock(), plans=[planned()])
    run(repository, model)
    assert model.allowed == [45.0, 25.0]


def test_a_guardian_breach_is_sent_back_once_with_the_cap_named(repository):
    model = Model(clock=Clock(), plans=[overdetailed(), planned()])
    outcome = run(repository, model)
    assert outcome.kind == "drawn"
    assert any("guardian: the label of r1" in reason for reason in model.plan_briefs[1].feedback)
    assert outcome.sent_back == model.plan_briefs[1].feedback
    assert model.plan_briefs[0].previous is None
    assert model.plan_briefs[1].previous == overdetailed().plan.model_dump_json(indent=2)


def test_a_fourth_breach_drops_the_case_with_its_reasons(repository):
    outcome = run(repository, Model(clock=Clock(), plans=[overdetailed()] * 4))
    assert outcome.kind == "dropped"
    assert any("guardian" in reason for reason in outcome.reasons)


def test_a_review_no_sends_the_plan_back_and_a_second_no_with_no_time_left_drops_it(repository):
    refusing = ReviewAnswers(answers=(RuleAnswer(rule="R4", verdict="no", reason="Every request shares it.", cites=()),))
    model = Model(clock=Clock(), plans=[planned(), planned()], reviews=[refusing, refusing], plan_seconds=26.0)
    outcome = run(repository, model)
    assert outcome.kind == "dropped"
    assert outcome.reasons == ("R4: Every request shares it.", "no time left for a retry")
    assert model.plan_briefs[1].feedback == ("R4: Every request shares it.",)
    assert outcome.sent_back == ("R4: Every request shares it.",)
    lines = stage_lines(Record(rulebook=3, outcome=outcome))
    assert [line.split(":")[0].strip() for line in lines] == ["plan attempt 1", "review attempt 1", "sent back", "plan attempt 2", "review attempt 2"]
    assert lines[2] == "    sent back: R4: Every request shares it."


def test_a_third_plan_is_drawn_when_the_first_two_are_refused_early(repository):
    model = Model(clock=Clock(), plans=[overdetailed(), overdetailed(), planned()])
    outcome = run(repository, model)
    assert (outcome.kind, len(model.plan_briefs)) == ("drawn", 3)
    assert outcome.sent_back == model.plan_briefs[1].feedback + model.plan_briefs[2].feedback


def test_a_broken_reply_keeps_the_refused_plan_and_its_reasons_for_the_next_attempt(repository):
    broken = RequestFailed("bad json", "schema_broken", None)
    model = Model(clock=Clock(), plans=[overdetailed(), broken, planned()])
    assert run(repository, model).kind == "drawn"
    second, third = model.plan_briefs[1:]
    assert (third.previous, third.feedback) == (second.previous, second.feedback + ("output: bad json",))


def test_a_review_that_cannot_be_read_is_asked_for_once_more(repository):
    model = Model(clock=Clock(), plans=[planned()], reviews=[RequestFailed("bad json", "schema_broken", None), yes_to_everything()])
    outcome = run(repository, model)
    assert (outcome.kind, len(model.plan_briefs), len(model.review_briefs)) == ("drawn", 1, 2)


def test_an_unsure_finding_keeps_the_draft(repository):
    answers = yes_to_everything().answers
    unsure = tuple(answer.model_copy(update={"cites": ()}) if answer.rule == "R3" else answer for answer in answers)
    outcome = run(repository, Model(clock=Clock(), plans=[planned()], reviews=[ReviewAnswers(answers=unsure)]))
    assert outcome.kind == "drawn"
    assert [finding.rule for finding in outcome.findings if finding.verdict == "unsure"] == ["R3"]


def test_the_model_may_leave_a_case_undrawn_under_a_rule(repository):
    answer = PlanAnswer(kind="undrawn", plan=None, undrawn=Undrawn(rule="R11", reason="A recursion fits neither layout."))
    outcome = run(repository, Model(clock=Clock(), plans=[answer]))
    assert (outcome.kind, outcome.rule) == ("undrawn", "R11")


def test_a_stage_that_runs_out_writes_nothing_and_says_where(repository):
    outcome = run(repository, Model(clock=Clock(), plans=[RequestFailed("past 45 s", "timed_out", None)]))
    assert (outcome.kind, outcome.stage) == ("out_of_time", "plan")


def test_a_declined_plan_drops_the_case_with_no_second_attempt(repository):
    model = Model(clock=Clock(), plans=[RequestFailed("the model declined the request", "refused", None)])
    outcome = run(repository, model)
    assert (outcome.kind, len(model.plan_briefs)) == ("dropped", 1)


@pytest.mark.parametrize(
    ("kind", "requests"),
    [("refused", 1), ("truncated", 2), ("schema_broken", 2), ("connection_lost", 2), ("unavailable", 2), ("unreadable", 2)],
)
def test_a_review_with_no_usable_reply_drops_the_case(repository, kind, requests):
    model = Model(clock=Clock(), plans=[planned()], reviews=[RequestFailed("no reply", kind, None)] * 2)
    outcome = run(repository, model)
    assert (outcome.kind, "no reply" in outcome.reasons[0], len(model.review_briefs)) == ("dropped", True, requests)


def test_a_retry_starts_only_when_fifty_seconds_remain(repository):
    model = Model(clock=Clock(), plans=[overdetailed(), planned()], plan_seconds=71.0)
    outcome = run(repository, model)
    assert outcome.kind == "dropped"
    assert outcome.reasons[-1] == "no time left for a retry"
    assert len(model.plan_briefs) == 1


def test_the_review_gets_what_is_left_of_the_case_less_the_time_to_stop_it(repository):
    model = Model(clock=Clock(), plans=[RequestFailed("bad json", "schema_broken", None), planned()], plan_seconds=48.0)
    outcome = run(repository, model)
    assert outcome.kind == "drawn"
    assert model.allowed == [45.0, 45.0, 19.0]
    assert model.plan_briefs[1].previous is None


def test_a_review_past_the_deadline_is_out_of_time(repository):
    model = Model(clock=Clock(), plans=[planned()], plan_seconds=119.5, reviews=[RequestFailed("past", "timed_out", None)])
    outcome = run(repository, model)
    assert (outcome.kind, outcome.stage) == ("out_of_time", "review")


def test_r9_asks_for_a_source_only_when_the_prose_states_a_measure():
    plan = recorded_plan("shared-ssl-context")
    assert not says_a_measure(plan)
    label = plan.parts[4].model_copy(update={"detail": Text(words="0.68 s across 30 requests", code=False)})
    assert says_a_measure(plan.model_copy(update={"parts": plan.parts[:4] + (label,) + plan.parts[5:]}))
