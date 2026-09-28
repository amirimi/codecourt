from datetime import datetime, timezone

import pytest

from app.cancellation_case import load_case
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
    current_identity,
    fold,
)


CASE = load_case()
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
    state = fold([])
    assert state.prediction is None
    assert state.current_source(CASE) == CASE.proposed_source
    with pytest.raises(CommandRejected, match="Record a prediction or skip it before running a check."):
        admit(CASE, state, RunCheck(kind="run", check="cancel"), ENVIRONMENT)


def test_an_uncertain_prediction_is_recorded_as_uncertain():
    state = fold(events(("predicted", {"expectation": "keeps_running", "confidence": 1, "note": "shield?"})))
    assert state.prediction.expectation == "keeps_running"
    assert state.prediction.confidence == 1
    admit(CASE, state, RunCheck(kind="run", check="normal"), ENVIRONMENT)


def test_a_skipped_prediction_is_distinct_from_any_prediction():
    state = fold(events(("prediction_skipped", {})))
    assert state.prediction.skipped
    admit(CASE, state, RunCheck(kind="run", check="cancel"), ENVIRONMENT)


def test_the_prediction_cannot_be_recorded_twice():
    state = fold(events(PREDICTED))
    with pytest.raises(CommandRejected, match="already recorded"):
        admit(CASE, state, Predict(kind="predict", expectation="cancelled"), ENVIRONMENT)
    with pytest.raises(CommandRejected, match="already recorded"):
        admit(CASE, state, SkipPrediction(kind="skip_prediction"), ENVIRONMENT)


def test_revisions_follow_evidence_and_leave_the_prediction_untouched():
    history = [PREDICTED]
    state = fold(events(*history))
    with pytest.raises(CommandRejected, match="Revise after a check has run."):
        admit(CASE, state, Revise(kind="revise", expectation="keeps_running"), ENVIRONMENT)

    history.append(("ran", run_payload("cancel", {"proposed": SHIELDED, "comparison": AWAITED})))
    history.append(("revised", {"expectation": "keeps_running", "confidence": 4, "note": None, "after_run": 2}))
    state = fold(events(*history))
    assert state.prediction.expectation == "unsure"
    assert [revision.expectation for revision in state.revisions] == ["keeps_running"]
    assert state.revisions[0].after_run == 2


def test_the_normal_check_never_settles_the_cancellation_claim():
    reading = interpret("normal", Observed({"proposed": ANSWERED, "comparison": ANSWERED}))
    assert reading.status == "unresolved"
    assert reading.reason == "This check never cancels the request, so it cannot settle the question."
    assert reading.versions_differ is False
    assert reading.requirement == "no_bearing"


def test_the_cancellation_check_contradicts_the_claim_for_the_shielded_version():
    reading = interpret("cancel", Observed({"proposed": SHIELDED, "comparison": AWAITED}))
    assert reading.status == "contradicted"
    assert reading.reason == "When the request finished, its worker was still waiting."
    assert reading.versions_differ is True
    assert reading.requirement == "differs"


def test_the_cancellation_check_supports_the_claim_when_the_worker_is_cancelled_first():
    reading = interpret("cancel", Observed({"proposed": AWAITED, "comparison": AWAITED}))
    assert reading.status == "supported"
    assert reading.versions_differ is False
    assert reading.requirement == "meets"


def test_pending_cancellation_at_request_end_does_not_support_the_claim():
    pending = {**AWAITED, "worker_at_request_end": "cancellation pending"}
    assert interpret("cancel", Observed({"proposed": pending, "comparison": AWAITED})).status == "contradicted"


@pytest.mark.parametrize(
    ("outcome", "reason"),
    [
        (Failed("timeout", "The check did not exit within 10 s and was stopped.", None, ""), "The harness failed before observing anything. The check did not exit within 10 s and was stopped."),
        (
            Observed({"proposed": {"status": "incomplete", "reason": "did not finish within 2.0 s"}, "comparison": AWAITED}),
            "The proposed version did not finish within 2.0 s. Nothing was observed about its worker.",
        ),
        (
            Observed({"proposed": {**SHIELDED, "request": "raised", "error": "NameError: name 'tsk' is not defined"}, "comparison": AWAITED}),
            "The proposed request raised NameError: name 'tsk' is not defined before cancellation could be observed.",
        ),
    ],
)
def test_execution_failures_leave_the_claim_unresolved(outcome, reason: str):
    reading = interpret("cancel", outcome)
    assert reading.status == "unresolved"
    assert reading.reason == reason
    assert reading.requirement == "no_bearing"


def test_an_edit_makes_earlier_runs_stale_and_restoring_makes_them_current():
    history = [PREDICTED, ("ran", run_payload("cancel", {"proposed": SHIELDED, "comparison": AWAITED}))]
    state = fold(events(*history))
    first = state.runs[0]
    assert stale_reasons(first.identity, current_identity(CASE, state, ENVIRONMENT)) == ()

    history.append(("edited", {"source": EDITED_SOURCE}))
    state = fold(events(*history))
    assert state.current_source(CASE) == EDITED_SOURCE
    assert stale_reasons(first.identity, current_identity(CASE, state, ENVIRONMENT)) == (
        "The code under review changed after this run.",
    )

    history.append(("edited", {"source": CASE.proposed_source}))
    state = fold(events(*history))
    assert stale_reasons(first.identity, current_identity(CASE, state, ENVIRONMENT)) == ()


def test_a_changed_environment_or_fixture_makes_a_run_stale():
    state = fold(events(PREDICTED, ("ran", run_payload("cancel", {"proposed": SHIELDED, "comparison": AWAITED}))))
    run_identity = state.runs[0].identity
    newer = Environment(implementation="CPython", python="3.13.1", platform="linux")
    assert stale_reasons(run_identity, current_identity(CASE, state, newer)) == (
        "The environment changed. This ran on CPython 3.12.11, and the runner now uses CPython 3.13.1.",
    )
    moved = RunIdentity(run_identity.snapshot, run_identity.comparison, "other", run_identity.environment)
    assert stale_reasons(run_identity, moved) == ("The check harness changed after this run.",)


def test_an_edit_must_be_admissible_and_different():
    state = fold(events(PREDICTED))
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
    state = fold(events(*history))
    with pytest.raises(CommandRejected, match="observed nothing to keep"):
        admit(CASE, state, Keep(kind="keep", run=2), ENVIRONMENT)
    admit(CASE, state, Keep(kind="keep", run=3), ENVIRONMENT)
    with pytest.raises(CommandRejected, match="No run 9"):
        admit(CASE, state, Keep(kind="keep", run=9), ENVIRONMENT)

    history.append(("kept", {"run": 3, "record": {}}))
    state = fold(events(*history))
    with pytest.raises(CommandRejected, match="already kept"):
        admit(CASE, state, Keep(kind="keep", run=3), ENVIRONMENT)

    history.append(("edited", {"source": EDITED_SOURCE}))
    history.append(("ran", run_payload("normal", {"proposed": ANSWERED, "comparison": ANSWERED})))
    state = fold(events(*history))
    with pytest.raises(CommandRejected, match="earlier snapshot"):
        admit(CASE, state, Keep(kind="keep", run=6), ENVIRONMENT)


def test_decisions_accumulate_and_the_latest_is_current():
    state = fold(
        events(
            PREDICTED,
            ("decided", {"decision": "need_context", "note": None}),
            ("decided", {"decision": "request_changes", "note": "C1 is not met under exclusive ownership."}),
        )
    )
    assert [decision.decision for decision in state.decisions] == ["need_context", "request_changes"]
    assert state.current_decision.decision == "request_changes"
    admit(CASE, state, Decide(kind="decide", decision="merge"), ENVIRONMENT)
