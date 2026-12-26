from datetime import date

import pytest
from inference.contracts import PlanLimited, SignInRefused

from illustrator.domain.outcome import Record
from illustrator.domain.plan import PlanAnswer, Undrawn
from illustrator.services.commands import deliver, draft, pick, verdicts
from illustrator.services.illustrate import illustrate
from illustrator.services.ports import ClosedPull
from illustrator.services.write import written_case
from tests.conftest import recorded_plan
from tests.fakes import FakeCheck, FakeForge, MemoryRecords, Store, UndrawnStore
from tests.test_illustrate import Clock, Model, planned, yes_to_everything


SHARED = "shared-ssl-context"
NETRC = "netrc-hostname-lookup"
FOLDER = f"app/fixtures/cases/{SHARED}"
TODAY = date(2026, 11, 7)


def drawn_record(repository) -> Record:
    store = UndrawnStore(repository)
    model = Model(clock=Clock(), plans=[planned()])
    return Record(rulebook=1, outcome=illustrate(store.read_case(SHARED), store.rulebook(), model, model, model.clock))


def test_pick_lists_the_undrawn_cases_in_practice_order_and_skips_open_pulls(repository):
    store = UndrawnStore(repository, written={SHARED: ("", "")})
    picked = pick(store, FakeForge(open_cases=frozenset({"redirect-auth-root-uri"})))
    assert picked == tuple(key for key in repository.practice_order() if key not in {SHARED, "redirect-auth-root-uri"})
    assert picked[0] == NETRC


def test_draft_writes_a_drawn_case_and_records_every_outcome(repository):
    store = UndrawnStore(repository)
    records = MemoryRecords()
    undrawn = PlanAnswer(kind="undrawn", plan=None, undrawn=Undrawn(rule="R11", reason="Neither layout fits."))
    model = Model(clock=Clock(), plans=[undrawn, planned()])
    drafted = draft((NETRC, SHARED), store, model, model, records, model.clock)
    assert [outcome.kind for outcome in drafted.outcomes] == ["undrawn", "drawn"]
    assert drafted.stopped is None
    assert records.get(NETRC).outcome.rule == "R11"
    case_yaml, svg = store.written[SHARED]
    assert "scene: certificate" in case_yaml and svg.startswith("<svg")


def test_draft_skips_a_case_that_already_has_a_drawing(repository):
    model = Model(clock=Clock(), plans=[])
    assert draft((SHARED,), Store(repository), model, model, MemoryRecords(), model.clock).outcomes == ()


@pytest.mark.parametrize("stopped", [PlanLimited(None), SignInRefused("expired")])
def test_a_limit_or_a_refused_sign_in_ends_the_draft_and_keeps_the_cases_before_it(repository, stopped):
    store, records = UndrawnStore(repository), MemoryRecords()
    model = Model(clock=Clock(), plans=[planned(), stopped, planned()])
    drafted = draft((SHARED, NETRC, "redirect-auth-root-uri"), store, model, model, records, model.clock)
    assert ([outcome.case for outcome in drafted.outcomes], drafted.stopped) == ([SHARED], stopped)
    assert (list(records.kept), list(store.written), len(model.plans)) == ([SHARED], [SHARED], 1)


def test_deliver_commits_each_case_on_a_branch_of_its_own_and_returns_to_where_it_started(repository):
    forge = FakeForge(branch="drafting", changed=(SHARED,))
    message = deliver(Store(repository), forge, FakeCheck(), MemoryRecords({SHARED: drawn_record(repository)}), TODAY)
    assert message.endswith("/pull/99")
    branch = f"illustrator/2026-11-07-{SHARED}"
    assert (forge.started, forge.commits, forge.pushed) == ([branch], [SHARED], [branch])
    assert forge.branch == "drafting"
    title, body = forge.pulls[0]
    assert title == f"Illustrations: {SHARED}"
    assert "A flow of 7 boxes, 5 wires and 10 steps, under rulebook version 1." in body


def test_deliver_commits_nothing_when_the_fixture_check_fails(repository):
    forge = FakeForge(changed=(SHARED,))
    message = deliver(Store(repository), forge, FakeCheck(passed=False), MemoryRecords({SHARED: drawn_record(repository)}), TODAY)
    assert message.startswith("The fixture check refused the drafts")
    assert (forge.started, forge.commits, forge.pulls) == ([], [], [])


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
