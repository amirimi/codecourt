from illustrator.domain.outcome import Record
from illustrator.domain.plan import PlanAnswer, Undrawn
from illustrator.services.batch import advance
from illustrator.services.commands import deliver, draft, pick, verdicts
from illustrator.services.illustrate import illustrate
from illustrator.services.ports import ClosedPull
from illustrator.services.write import written_case
from tests.conftest import recorded_plan
from tests.fakes import FakeBatcher, FakeCheck, FakeForge, MemoryPending, MemoryRecords, Store, UndrawnStore
from tests.test_illustrate import Clock, Model, planned, yes_to_everything


SHARED = "shared-ssl-context"
NETRC = "netrc-hostname-lookup"
FOLDER = f"app/fixtures/cases/{SHARED}"


def drawn_record(repository) -> Record:
    store = UndrawnStore(repository)
    model = Model(clock=Clock(), plans=[planned()])
    return Record(rulebook=1, outcome=illustrate(store.read_case(SHARED), store.rulebook(), model, model, model.clock))


def test_pick_lists_the_undrawn_cases_in_practice_order_and_skips_open_pulls(repository):
    picked = pick(Store(repository), FakeForge(open_cases=frozenset({"redirect-auth-root-uri"})))
    assert picked == (NETRC, "redirect-auth-default-ports", "shield-keeps-worker", "fire-and-forget-audit", "swallowed-cancellation", "taskgroup-batch", "shutdown-before-cleanup")


def test_draft_writes_a_drawn_case_and_records_every_outcome(repository):
    store = UndrawnStore(repository)
    records = MemoryRecords()
    undrawn = PlanAnswer(kind="undrawn", plan=None, undrawn=Undrawn(rule="R11", reason="Neither layout fits."))
    model = Model(clock=Clock(), plans=[undrawn, planned()])
    outcomes = draft((NETRC, SHARED), store, model, model, records, model.clock)
    assert [outcome.kind for outcome in outcomes] == ["undrawn", "drawn"]
    assert records.get(NETRC).outcome.rule == "R11"
    case_yaml, svg = store.written[SHARED]
    assert "scene: certificate" in case_yaml and svg.startswith("<svg")


def test_draft_skips_a_case_that_already_has_a_drawing(repository):
    model = Model(clock=Clock(), plans=[])
    assert draft((SHARED,), Store(repository), model, model, MemoryRecords(), model.clock) == ()


def test_deliver_checks_the_fixtures_commits_each_case_and_opens_one_pull(repository):
    forge = FakeForge(changed=(SHARED,))
    message = deliver(Store(repository), forge, FakeCheck(), MemoryRecords({SHARED: drawn_record(repository)}))
    assert message.endswith("/pull/99")
    assert (forge.commits, forge.pushed) == ([SHARED], ["illustrator/2026-11-07"])
    title, body = forge.pulls[0]
    assert title == f"Illustrations: {SHARED}"
    assert "A flow of 7 boxes, 5 wires and 10 steps, under rulebook version 1." in body


def test_deliver_commits_nothing_when_the_fixture_check_fails(repository):
    forge = FakeForge(changed=(SHARED,))
    message = deliver(Store(repository), forge, FakeCheck(passed=False), MemoryRecords({SHARED: drawn_record(repository)}))
    assert message.startswith("The fixture check refused the drafts")
    assert (forge.commits, forge.pulls) == ([], [])


def test_verdicts_say_kept_edited_or_dropped(repository):
    record = drawn_record(repository)
    records = MemoryRecords({SHARED: record})
    pull = ClosedPull(number=60, merged=True, cases=(SHARED,))
    as_drafted = written_case(UndrawnStore(repository).case_yaml(SHARED), record.outcome.plan)
    kept = FakeForge(closed=(pull,), on_main={f"{FOLDER}/illustration.svg": record.outcome.svg, f"{FOLDER}/case.yaml": as_drafted})
    assert verdicts(kept, records) == (f"#60 {SHARED}: kept",)
    edited = FakeForge(closed=(pull,), on_main={f"{FOLDER}/illustration.svg": "<svg/>", f"{FOLDER}/case.yaml": as_drafted})
    assert verdicts(edited, records) == (f"#60 {SHARED}: edited the drawing",)
    assert verdicts(FakeForge(closed=(pull,)), records) == (f"#60 {SHARED}: dropped",)


def test_a_batched_plan_that_fails_a_check_goes_back_with_its_reasons(repository):
    store = Store(repository)
    pending = MemoryPending()
    batcher = FakeBatcher()
    clock = Clock()
    lines = advance((NETRC,), store, batcher, pending, MemoryRecords(), clock)
    assert lines[-1] == "Sent 1 requests in batch batch-1. Run draft --batch again once it ends."
    assert batcher.submitted[0][0].custom_id == f"{NETRC}--plan--1"
    batcher.ended = False
    assert advance((), store, batcher, pending, MemoryRecords(), clock)[0] == f"{NETRC}: the plan batch is still running"
    batcher.ended = True
    batcher.replies = {f"{NETRC}--plan--1": planned().model_dump_json()}
    advance((), store, batcher, pending, MemoryRecords(), clock)
    assert pending.kept[NETRC].attempt == 2
    assert any(reason.startswith("R7") for reason in pending.kept[NETRC].feedback)


def test_a_batched_case_moves_one_stage_per_run_until_it_is_drawn(repository):
    store = UndrawnStore(repository)
    pending = MemoryPending()
    records = MemoryRecords()
    batcher = FakeBatcher()
    clock = Clock()
    advance((SHARED,), store, batcher, pending, records, clock)
    batcher.replies = {f"{SHARED}--plan--1": planned().model_dump_json()}
    advance((), store, batcher, pending, records, clock)
    assert pending.kept[SHARED].stage == "review"
    assert batcher.submitted[-1][0].review is not None
    batcher.replies = {f"{SHARED}--review--1": yes_to_everything().model_dump_json()}
    lines = advance((), store, batcher, pending, records, clock)
    assert lines == (f"{SHARED}: drawn",)
    assert records.get(SHARED).outcome.kind == "drawn"
    assert SHARED in store.written and pending.kept == {}
