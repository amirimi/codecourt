import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.cases import find_case
from app.cases.model import AuthoredCase, sha256_text
from app.checks import event_for, reproduction_payload, retained_record
from app.execution import BROWSER_LIMITS, BrowserExecution, Execution
from app.investigation_payloads import call_binding
from app.investigation import (
    CommandRejected,
    CommandType,
    Decide,
    EditSource,
    Event,
    Keep,
    Kept,
    Predict,
    RunCheck,
    Reproduce,
    SkipPrediction,
    View,
    admit,
    current_identity,
    current_script,
    fold,
)
from app.runtime import pinned_environment, pinned_runtime
from tests.support import native


CANCELLATION = find_case("inference-request-cancellation")
TENANT = find_case("tenant-profile-cache")
assert CANCELLATION is not None and TENANT is not None
ENVIRONMENT = pinned_environment()
START = datetime(2026, 9, 28, 12, 0, tzinfo=timezone.utc)


class Log:
    """An investigation driven through the same admission and execution path the API uses."""

    def __init__(self, case: AuthoredCase) -> None:
        self.case = case
        self.events: list[Event] = []

    @property
    def state(self):
        return fold(self.case, self.events)

    def current_view(self) -> View:
        state = self.state
        identity = current_identity(self.case, state, ENVIRONMENT).record()
        return View.model_validate({"seq": state.last_seq, "identity": identity})

    def command(self, command: CommandType) -> Event:
        """Submit as a client that has just loaded the current state, which is what every test here needs."""
        if command.view is None and not isinstance(command, Reproduce):
            command = command.model_copy(update={"view": self.current_view()})
        admit(self.case, self.state, command, ENVIRONMENT)
        seq = len(self.events) + 1
        event_id = f"event-{seq:04d}-0000"
        at = START + timedelta(minutes=seq)
        kind, payload = event_for(self.case, self.state, command, ENVIRONMENT, event_id, at)
        event = Event(id=event_id, seq=seq, kind=kind, payload=payload, created_at=at)
        self.events.append(event)
        return event

    def run(self, check: str):
        script = current_script(self.case, self.state, check)
        self.command(RunCheck(kind="run", check=check, execution=Execution.model_validate(native.execution(script))))
        return self.state.runs[-1]

    def reproduce(self, kept, script: str | None = None):
        """Run the kept file natively as the browser would, then submit what it printed."""
        executed = native.execution(script or kept.record["reproduction"]["script"])
        executed["script_sha256"] = kept.record["reproduction"]["script_sha256"]
        return self.command(Reproduce(kind="reproduce", check=kept.id, execution=Execution.model_validate(executed)))

    def keep(self, run):
        event = self.command(Keep(kind="keep", run=run.seq))
        return self.state.kept_check(event.id)


def test_a_run_records_what_it_executed_against_and_where():
    log = Log(CANCELLATION)
    log.command(Predict(kind="predict", expectation="unsure"))
    run = log.run("cancel")
    assert run.identity.snapshot == CANCELLATION.snapshot_identity(CANCELLATION.proposed_source)
    assert run.identity.fixture == CANCELLATION.fixture_identity
    assert run.identity.environment == ENVIRONMENT
    assert run.executed == BrowserExecution(
        runtime=pinned_runtime(),
        script_sha256=sha256_text(current_script(CANCELLATION, log.state, "cancel")),
        limits=BROWSER_LIMITS,
    )
    assert run.outcome.versions["proposed"]["worker_at_request_end"] == "still waiting"


def test_an_approval_of_one_snapshot_never_reaches_a_record_of_another():
    log = Log(CANCELLATION)
    log.command(Predict(kind="predict", expectation="cancelled"))
    log.command(EditSource(kind="edit", source=CANCELLATION.base_source))
    assert log.run("cancel").outcome.versions["proposed"]["worker_at_request_end"] == "cancelled"
    log.command(Decide(kind="decide", decision="merge", note="direct await cancels the worker"))
    log.command(EditSource(kind="edit", source=CANCELLATION.proposed_source))
    shielded = log.run("cancel")
    record = log.keep(shielded).record

    assert record["interpretation"]["status"] == "contradicted"
    assert record["decision"] is None
    assert record["calls_on_other_code"] == [
        {
            "label": "Merge",
            "snapshot": f"edited {CANCELLATION.snapshot_identity(CANCELLATION.base_source)[:7]}",
            "reasons": ["The code under review changed after this call."],
            "at": record["calls_on_other_code"][0]["at"],
        }
    ]


def test_reaffirming_binds_a_call_to_the_code_now_under_review():
    log = Log(CANCELLATION)
    log.command(SkipPrediction(kind="skip_prediction"))
    log.command(Decide(kind="decide", decision="merge"))
    log.command(EditSource(kind="edit", source=CANCELLATION.base_source))
    run = log.run("cancel")
    log.command(Decide(kind="decide", decision="merge", note="reaffirmed after the edit"))
    record = log.keep(run).record
    assert record["decision"]["label"] == "Merge"
    assert record["decision"]["note"] == "reaffirmed after the edit"
    assert record["decision"]["snapshot"] == f"edited {run.identity.snapshot[:7]}"
    assert [call["snapshot"] for call in record["calls_on_other_code"]] == [
        f"proposed {CANCELLATION.snapshot_identity(CANCELLATION.proposed_source)[:7]}"
    ]


def test_a_kept_record_carries_claim_code_test_command_observation_interpretation_and_limits():
    log = Log(CANCELLATION)
    log.command(Predict(kind="predict", expectation="keeps_running", confidence=2, note="shield protects it"))
    log.run("normal")
    cancel = log.run("cancel")
    log.command(Decide(kind="decide", decision="request_changes", note="C1 is not met."))
    record = log.keep(cancel).record
    assert record["claim"]["text"] == CANCELLATION.claim
    assert record["claim"]["assumption"] == CANCELLATION.assumption
    assert record["requirement"]["id"] == "C1"
    assert record["prediction"]["label"] == "The worker keeps running"
    assert record["prediction"]["confidence_label"] == "Leaning"
    assert record["prediction"]["snapshot"] == cancel.identity.snapshot[:7]
    assert record["test"]["check"] == "cancel"
    assert record["observation"]["provenance"] == "reported by your browser"
    assert record["execution"]["label"] == "Pyodide 314.0.7 (CPython 3.14.2)"
    assert record["execution"]["limits"] == BROWSER_LIMITS
    assert record["execution"]["note"] == "Your browser enforced these limits. Running the exported file directly does not."
    assert record["environment"]["runtime"] == "Pyodide 314.0.7"
    assert record["interpretation"]["status"] == "contradicted"
    assert record["decision"]["label"] == "Request changes"
    assert record["calls_on_other_code"] == []
    assert any("provider" in limitation for limitation in record["limitations"])


def test_a_skipped_prediction_is_kept_as_an_absence_of_evidence():
    log = Log(CANCELLATION)
    log.command(SkipPrediction(kind="skip_prediction"))
    record = log.keep(log.run("cancel")).record
    assert record["prediction"]["skipped"] is True
    assert "says nothing about prior expectation" in record["prediction"]["meaning"]


@pytest.mark.parametrize(("case", "check"), [(CANCELLATION, "cancel"), (TENANT, "two_tenants"), (TENANT, "repeat")])
def test_a_kept_check_reproduces_in_the_runner_and_standalone(tmp_path: Path, case: AuthoredCase, check: str):
    log = Log(case)
    log.command(SkipPrediction(kind="skip_prediction"))
    kept = log.keep(log.run(check))
    log.reproduce(kept)
    assert log.state.reproductions[-1].reproduced is True

    path = tmp_path / kept.record["reproduction"]["file"]
    path.write_text(kept.record["reproduction"]["script"])
    process = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=30)
    assert process.returncode == 0, process.stderr
    assert json.loads(process.stdout)["versions"] == kept.record["observation"]["document"]["versions"]


def test_a_tampered_record_does_not_reproduce_and_says_where():
    log = Log(CANCELLATION)
    log.command(SkipPrediction(kind="skip_prediction"))
    kept = log.keep(log.run("cancel"))
    script = kept.record["reproduction"]["script"].replace("'still waiting'", "'cancelled'", 2)
    tampered = type(kept)(kept.id, kept.seq, kept.run, {**kept.record, "reproduction": {**kept.record["reproduction"], "script": script}}, kept.at)
    reproduction = reproduction_payload(tampered, Execution.model_validate(native.execution(script)))
    assert reproduction["reproduced"] is False
    assert "versions.proposed.worker: recorded 'cancelled', observed 'still waiting'" in reproduction["differences"]


def test_a_reproduction_must_run_the_kept_file_and_agree_with_its_own_exit_status():
    log = Log(CANCELLATION)
    log.command(SkipPrediction(kind="skip_prediction"))
    kept = log.keep(log.run("cancel"))
    other = kept.record["reproduction"]["script"] + "\n"
    executed = Execution.model_validate(native.execution(other))
    with pytest.raises(CommandRejected) as refused:
        admit(CANCELLATION, log.state, Reproduce(kind="reproduce", check=kept.id, execution=executed), ENVIRONMENT)
    assert refused.value.code == "script_mismatch"

    honest = native.execution(kept.record["reproduction"]["script"])
    document = json.loads(honest["result"]["stdout"])
    document["versions"]["proposed"]["worker"] = "cancelled"
    lying = Execution.model_validate({**honest, "result": {**honest["result"], "stdout": json.dumps(document)}})
    with pytest.raises(CommandRejected) as refused:
        admit(CANCELLATION, log.state, Reproduce(kind="reproduce", check=kept.id, execution=lying), ENVIRONMENT)
    assert refused.value.code == "malformed_observation"
    assert refused.value.status == 422


def test_a_reproduction_records_where_it_ran():
    log = Log(TENANT)
    log.command(SkipPrediction(kind="skip_prediction"))
    kept = log.keep(log.run("two_tenants"))
    log.reproduce(kept)
    reproduction = log.state.reproductions[-1]
    assert reproduction.executed == BrowserExecution(
        runtime=pinned_runtime(), script_sha256=kept.record["reproduction"]["script_sha256"], limits=BROWSER_LIMITS
    )


def legacy_record(log: Log, run, decision_seq: int):
    """A kept record in the shape written before calls were bound: the latest call copied whatever it covered."""
    state = log.state
    record = retained_record(log.case, state, run, "legacy-check", START + timedelta(hours=1))
    call = next(entry for entry in state.decisions if entry.seq == decision_seq)
    record.pop("calls_on_other_code")
    record["decision"] = {"decision": call.decision, "label": "Merge", "note": call.note, "at": call.at.isoformat()}
    return Kept(id="legacy-check", seq=len(log.events) + 1, run=run.seq, record=record, at=START + timedelta(hours=1))


def raw(log: Log, kind: str, payload: dict) -> Event:
    seq = len(log.events) + 1
    event = Event(id=f"event-{seq:04d}-raw", seq=seq, kind=kind, payload=payload, created_at=START + timedelta(minutes=seq))
    log.events.append(event)
    return event


@pytest.mark.parametrize("case", [CANCELLATION, TENANT])
def test_a_legacy_call_before_any_run_on_the_same_code_keeps_the_code_and_says_the_context_is_unknown(case):
    log = Log(case)
    log.command(SkipPrediction(kind="skip_prediction"))
    decided = raw(log, "decided", {"decision": "merge", "note": "made before any run"})
    run = log.run(case.checks[-1].key)
    binding = call_binding(case, log.state, legacy_record(log, run, decided.seq))
    assert binding["status"] == "same_code_unknown_context"
    assert binding["snapshot"] == f"proposed {run.identity.snapshot[:7]}"
    assert binding["reasons"] == ["The harness and interpreter this call covered were never recorded."]


def test_a_legacy_call_on_different_code_is_other_code():
    log = Log(CANCELLATION)
    log.command(SkipPrediction(kind="skip_prediction"))
    log.command(EditSource(kind="edit", source=CANCELLATION.base_source))
    decided = raw(log, "decided", {"decision": "merge", "note": "on the direct await"})
    log.command(EditSource(kind="edit", source=CANCELLATION.proposed_source))
    run = log.run("cancel")
    binding = call_binding(CANCELLATION, log.state, legacy_record(log, run, decided.seq))
    assert binding["status"] == "other_code"
    assert binding["snapshot"] == f"edited {CANCELLATION.snapshot_identity(CANCELLATION.base_source)[:7]}"


@pytest.mark.parametrize("case", [CANCELLATION, TENANT])
def test_a_legacy_call_after_a_run_on_the_same_code_is_known_to_cover_it(case):
    log = Log(case)
    log.command(SkipPrediction(kind="skip_prediction"))
    run = log.run(case.checks[-1].key)
    decided = raw(log, "decided", {"decision": "merge", "note": "after the run"})
    binding = call_binding(case, log.state, legacy_record(log, run, decided.seq))
    assert binding["status"] == "covers"
    assert binding["reasons"] == []


def test_a_call_whose_recorded_interpreter_differs_is_other_context():
    log = Log(TENANT)
    log.command(SkipPrediction(kind="skip_prediction"))
    run = log.run("two_tenants")
    basis = {**run.identity.record(), "environment": {"implementation": "CPython", "python": "3.11.9", "platform": "linux"}}
    decided = raw(log, "decided", {"decision": "merge", "note": None, "basis": basis, "evidence": [run.seq]})
    binding = call_binding(TENANT, log.state, legacy_record(log, run, decided.seq))
    assert binding["status"] == "other_context"
    assert binding["reasons"] == [
        "The runtime changed. This call used CPython 3.11.9 on the LiCode server, "
        "and checks now run in Pyodide 314.0.7 (CPython 3.14.2) in your browser."
    ]
