from datetime import datetime, timezone

import pytest

from app.cases import find_case
from app.evidence import (
    Environment,
    Failed,
    Observed,
    RunIdentity,
    interpret,
    stale_reasons,
)
from app.investigation import (
    CommandRejected,
    Decide,
    EditSource,
    Event,
    Keep,
    Predict,
    Revise,
    RunCheck,
    SkipPrediction,
    admit,
    call_reasons,
    current_identity,
    fold,
)


CASE = find_case("inference-request-cancellation")
assert CASE is not None
AT = datetime(2026, 9, 28, 12, 0, tzinfo=timezone.utc)
ENVIRONMENT = Environment(implementation="CPython", python="3.12.11", platform="linux")

SHIELDED = {
    "status": "observed",
    "request": "cancelled",
    "worker_at_request_end": "still waiting",
    "worker": "still waiting",
    "worker_received_cancellation": False,
}
AWAITED = {
    "status": "observed",
    "request": "cancelled",
    "worker_at_request_end": "cancelled",
    "worker": "cancelled",
    "worker_received_cancellation": True,
}
ANSWERED = {
    "status": "observed",
    "request": "completed",
    "value": "answer",
    "worker_at_request_end": "completed",
    "worker": "completed",
    "worker_received_cancellation": False,
}

EDITED_SOURCE = CASE.proposed_source.replace("        raise\n", "        task.cancel()\n        raise\n")


def identity(source: str = CASE.proposed_source, environment: Environment = ENVIRONMENT) -> RunIdentity:
    return RunIdentity(
        snapshot=CASE.snapshot_identity(source),
        comparison=CASE.comparison_identity,
        fixture=CASE.fixture_identity,
        environment=environment,
    )


def run_payload(check: str, versions: dict | None, source: str = CASE.proposed_source) -> dict:
    run_identity = identity(source)
    if versions is None:
        outcome = {"status": "harness_failure", "kind": "timeout", "detail": "stopped", "exit_status": None, "stderr": ""}
    else:
        outcome = {"status": "completed", "document": {"check": check, "environment": ENVIRONMENT.record(), "versions": versions}}
    return {
        "check": check,
        "identity": run_identity.record(),
        "sources": {"proposed": source, "comparison": CASE.base_source},
        "harness": CASE.harness_source,
        "regression_test": CASE.regression_test(check),
        "command": ["python3", "-I", "check.py"],
        "limits": {},
        "duration_ms": 120,
        "outcome": outcome,
    }


def events(*items: tuple[str, dict]) -> list[Event]:
    return [
        Event(id=f"event-{seq}", seq=seq, kind=kind, payload=payload, created_at=AT)
        for seq, (kind, payload) in enumerate(items, start=1)
    ]


PREDICTED = ("predicted", {"expectation": "unsure", "confidence": None, "note": None})


def test_an_empty_investigation_waits_for_a_prediction():
    state = fold(CASE, [])
    assert state.prediction is None
    assert state.current_source(CASE) == CASE.proposed_source
    with pytest.raises(CommandRejected, match="Record a prediction or skip it before running a check."):
        admit(CASE, state, RunCheck(kind="run", check="cancel"), ENVIRONMENT)


def test_an_uncertain_prediction_is_recorded_as_uncertain():
    state = fold(CASE, events(("predicted", {"expectation": "keeps_running", "confidence": 1, "note": "shield?"})))
    assert state.prediction.expectation == "keeps_running"
    assert state.prediction.confidence == 1
    admit(CASE, state, RunCheck(kind="run", check="normal"), ENVIRONMENT)


def test_a_skipped_prediction_is_distinct_from_any_prediction():
    state = fold(CASE, events(("prediction_skipped", {})))
    assert state.prediction.skipped
    admit(CASE, state, RunCheck(kind="run", check="cancel"), ENVIRONMENT)


def test_the_prediction_cannot_be_recorded_twice():
    state = fold(CASE, events(PREDICTED))
    with pytest.raises(CommandRejected, match="already recorded"):
        admit(CASE, state, Predict(kind="predict", expectation="cancelled"), ENVIRONMENT)
    with pytest.raises(CommandRejected, match="already recorded"):
        admit(CASE, state, SkipPrediction(kind="skip_prediction"), ENVIRONMENT)


def test_revisions_follow_evidence_and_leave_the_prediction_untouched():
    history = [PREDICTED]
    state = fold(CASE, events(*history))
    with pytest.raises(CommandRejected, match="Revise after a check has run."):
        admit(CASE, state, Revise(kind="revise", expectation="keeps_running"), ENVIRONMENT)

    history.append(("ran", run_payload("cancel", {"proposed": SHIELDED, "comparison": AWAITED})))
    history.append(("revised", {"expectation": "keeps_running", "confidence": 4, "note": None, "after_run": 2}))
    state = fold(CASE, events(*history))
    assert state.prediction.expectation == "unsure"
    assert [revision.expectation for revision in state.revisions] == ["keeps_running"]
    assert state.revisions[0].after_run == 2


def test_the_normal_check_never_settles_the_cancellation_claim():
    reading = interpret(CASE, "normal", Observed({"proposed": ANSWERED, "comparison": ANSWERED}))
    assert reading.status == "unresolved"
    assert reading.reason == "This check never cancels the request, so it cannot settle the question."
    assert reading.versions_differ is False
    assert reading.requirement == "no_bearing"


def test_the_cancellation_check_contradicts_the_claim_for_the_shielded_version():
    reading = interpret(CASE, "cancel", Observed({"proposed": SHIELDED, "comparison": AWAITED}))
    assert reading.status == "contradicted"
    assert reading.reason == "When the request finished, its worker was still waiting."
    assert reading.versions_differ is True
    assert reading.requirement == "differs"


def test_the_cancellation_check_supports_the_claim_when_the_worker_is_cancelled_first():
    reading = interpret(CASE, "cancel", Observed({"proposed": AWAITED, "comparison": AWAITED}))
    assert reading.status == "supported"
    assert reading.versions_differ is False
    assert reading.requirement == "meets"


def test_pending_cancellation_at_request_end_does_not_support_the_claim():
    pending = {**AWAITED, "worker_at_request_end": "cancellation pending"}
    assert interpret(CASE, "cancel", Observed({"proposed": pending, "comparison": AWAITED})).status == "contradicted"


@pytest.mark.parametrize(
    ("outcome", "reason"),
    [
        (Failed("timeout", "The check did not exit within 10 s and was stopped.", None, ""), "The harness failed before observing anything. The check did not exit within 10 s and was stopped."),
        (
            Observed({"proposed": {"status": "incomplete", "reason": "did not finish within 2.0 s"}, "comparison": AWAITED}),
            "The proposed version did not finish within 2.0 s. Nothing was observed about the question.",
        ),
        (
            Observed({"proposed": {**SHIELDED, "request": "raised", "error": "NameError: name 'tsk' is not defined"}, "comparison": AWAITED}),
            "The proposed request raised NameError: name 'tsk' is not defined before cancellation could be observed.",
        ),
    ],
)
def test_execution_failures_leave_the_claim_unresolved(outcome, reason: str):
    reading = interpret(CASE, "cancel", outcome)
    assert reading.status == "unresolved"
    assert reading.reason == reason
    assert reading.requirement == "no_bearing"


def test_an_edit_makes_earlier_runs_stale_and_restoring_makes_them_current():
    history = [PREDICTED, ("ran", run_payload("cancel", {"proposed": SHIELDED, "comparison": AWAITED}))]
    state = fold(CASE, events(*history))
    first = state.runs[0]
    assert stale_reasons(first.identity, current_identity(CASE, state, ENVIRONMENT), "run") == ()

    history.append(("edited", {"source": EDITED_SOURCE}))
    state = fold(CASE, events(*history))
    assert state.current_source(CASE) == EDITED_SOURCE
    assert stale_reasons(first.identity, current_identity(CASE, state, ENVIRONMENT), "run") == (
        "The code under review changed after this run.",
    )

    history.append(("edited", {"source": CASE.proposed_source}))
    state = fold(CASE, events(*history))
    assert stale_reasons(first.identity, current_identity(CASE, state, ENVIRONMENT), "run") == ()


def test_a_changed_environment_or_fixture_makes_a_run_stale():
    state = fold(CASE, events(PREDICTED, ("ran", run_payload("cancel", {"proposed": SHIELDED, "comparison": AWAITED}))))
    run_identity = state.runs[0].identity
    newer = Environment(implementation="CPython", python="3.13.1", platform="linux")
    assert stale_reasons(run_identity, current_identity(CASE, state, newer), "run") == (
        "The environment changed. This run used CPython 3.12.11, and the runner now uses CPython 3.13.1.",
    )
    moved = RunIdentity(run_identity.snapshot, run_identity.comparison, "other", run_identity.environment)
    assert stale_reasons(run_identity, moved, "run") == ("The check harness changed after this run.",)


def test_an_edit_must_be_admissible_and_different():
    state = fold(CASE, events(PREDICTED))
    with pytest.raises(CommandRejected, match="Line 2 uses Import"):
        admit(CASE, state, EditSource(kind="edit", source="async def run_request(worker, audit):\n    import os\n"), ENVIRONMENT)
    with pytest.raises(CommandRejected, match="already the code under review"):
        admit(CASE, state, EditSource(kind="edit", source=CASE.proposed_source), ENVIRONMENT)


def test_only_current_completed_runs_can_be_kept_once():
    history = [
        PREDICTED,
        ("ran", run_payload("cancel", None)),
        ("ran", run_payload("cancel", {"proposed": SHIELDED, "comparison": AWAITED})),
    ]
    state = fold(CASE, events(*history))
    with pytest.raises(CommandRejected, match="observed nothing to keep"):
        admit(CASE, state, Keep(kind="keep", run=2), ENVIRONMENT)
    admit(CASE, state, Keep(kind="keep", run=3), ENVIRONMENT)
    with pytest.raises(CommandRejected, match="No run 9"):
        admit(CASE, state, Keep(kind="keep", run=9), ENVIRONMENT)

    history.append(("kept", {"run": 3, "record": {}}))
    state = fold(CASE, events(*history))
    with pytest.raises(CommandRejected, match="already kept"):
        admit(CASE, state, Keep(kind="keep", run=3), ENVIRONMENT)

    history.append(("edited", {"source": EDITED_SOURCE}))
    history.append(("ran", run_payload("normal", {"proposed": ANSWERED, "comparison": ANSWERED})))
    state = fold(CASE, events(*history))
    with pytest.raises(CommandRejected, match="earlier snapshot"):
        admit(CASE, state, Keep(kind="keep", run=6), ENVIRONMENT)


def test_decisions_accumulate_and_the_latest_is_current():
    state = fold(
        CASE,
        events(
            PREDICTED,
            ("decided", {"decision": "need_context", "note": None}),
            ("decided", {"decision": "request_changes", "note": "C1 is not met under exclusive ownership."}),
        )
    )
    assert [decision.decision for decision in state.decisions] == ["need_context", "request_changes"]
    assert state.latest_decision.decision == "request_changes"
    admit(CASE, state, Decide(kind="decide", decision="merge"), ENVIRONMENT)


def decided(decision: str, source: str = CASE.proposed_source, environment: Environment = ENVIRONMENT) -> tuple[str, dict]:
    return (
        "decided",
        {"decision": decision, "note": None, "basis": identity(source, environment).record(), "evidence": []},
    )


def test_a_call_covers_only_the_snapshot_it_was_made_on():
    history = [
        PREDICTED,
        ("edited", {"source": CASE.base_source}),
        ("ran", run_payload("cancel", {"proposed": AWAITED, "comparison": AWAITED}, CASE.base_source)),
        decided("merge", CASE.base_source),
        ("edited", {"source": CASE.proposed_source}),
    ]
    state = fold(CASE, events(*history))
    current = current_identity(CASE, state, ENVIRONMENT)
    assert state.latest_decision.decision == "merge"
    assert state.latest_decision.snapshot == CASE.snapshot_identity(CASE.base_source)
    assert state.call_covering(current) is None
    assert call_reasons(state.latest_decision, current) == ("The code under review changed after this call.",)


def test_restoring_the_reviewed_source_restores_the_call_made_on_it():
    history = [
        PREDICTED,
        ("edited", {"source": CASE.base_source}),
        decided("merge", CASE.base_source),
        ("edited", {"source": CASE.proposed_source}),
        decided("request_changes"),
        ("edited", {"source": CASE.base_source}),
    ]
    state = fold(CASE, events(*history))
    current = current_identity(CASE, state, ENVIRONMENT)
    assert state.latest_decision.decision == "request_changes"
    assert state.call_covering(current).decision == "merge"


def test_a_changed_interpreter_asks_for_the_call_again():
    state = fold(CASE, events(PREDICTED, decided("merge")))
    newer = Environment(implementation="CPython", python="3.13.1", platform="linux")
    assert state.call_covering(current_identity(CASE, state, ENVIRONMENT)).decision == "merge"
    assert state.call_covering(current_identity(CASE, state, newer)) is None


def test_a_legacy_call_takes_its_basis_from_a_run_on_the_same_snapshot():
    state = fold(
        CASE,
        events(
            PREDICTED,
            ("ran", run_payload("cancel", {"proposed": SHIELDED, "comparison": AWAITED})),
            ("decided", {"decision": "request_changes", "note": None}),
        ),
    )
    call = state.latest_decision
    assert call.basis_inferred is True
    assert call.basis == state.runs[0].identity
    assert call.evidence == (state.runs[0].seq,)
    assert state.call_covering(current_identity(CASE, state, ENVIRONMENT)) == call


def test_a_legacy_call_without_a_run_on_its_snapshot_has_an_unknown_basis():
    state = fold(CASE, events(PREDICTED, ("decided", {"decision": "merge", "note": None})))
    call = state.latest_decision
    assert call.basis is None
    assert call.snapshot == CASE.snapshot_identity(CASE.proposed_source)
    assert call_reasons(call, current_identity(CASE, state, ENVIRONMENT)) == (
        "This call was recorded before calls noted the harness and interpreter they covered.",
    )


def test_predictions_and_revisions_name_the_snapshot_they_were_made_on():
    state = fold(
        CASE,
        events(
            ("edited", {"source": EDITED_SOURCE}),
            PREDICTED,
            ("ran", run_payload("cancel", {"proposed": SHIELDED, "comparison": AWAITED}, EDITED_SOURCE)),
            ("edited", {"source": CASE.proposed_source}),
            ("revised", {"expectation": "keeps_running", "confidence": None, "note": None, "after_run": 3}),
        ),
    )
    assert state.prediction.snapshot == CASE.snapshot_identity(EDITED_SOURCE)
    assert state.revisions[0].snapshot == CASE.snapshot_identity(CASE.proposed_source)


def test_commands_name_only_what_the_case_offers():
    state = fold(CASE, events(PREDICTED))
    with pytest.raises(CommandRejected, match="not one this case offers"):
        admit(CASE, state, RunCheck(kind="run", check="two_tenants"), ENVIRONMENT)
    with pytest.raises(CommandRejected, match="not one this case offers"):
        admit(CASE, fold(CASE, []), Predict(kind="predict", expectation="leaks"), ENVIRONMENT)
