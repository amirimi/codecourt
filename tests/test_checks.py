import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.cases import find_case
from app.cases.model import AuthoredCase
from app.checks import event_for, reproduction_payload
from app.evidence import current_environment
from app.investigation import (
    CommandType,
    Decide,
    EditSource,
    Event,
    Keep,
    Predict,
    RunCheck,
    SkipPrediction,
    admit,
    fold,
)
from app.probe_runner import DEFAULT_LIMITS, ProbeRunner


CANCELLATION = find_case("inference-request-cancellation")
TENANT = find_case("tenant-profile-cache")
assert CANCELLATION is not None and TENANT is not None
RUNNER = ProbeRunner(sys.executable, DEFAULT_LIMITS)
ENVIRONMENT = current_environment()
START = datetime(2026, 9, 28, 12, 0, tzinfo=timezone.utc)


class Log:
    """An investigation driven through the same admission and execution path the API uses."""

    def __init__(self, case: AuthoredCase) -> None:
        self.case = case
        self.events: list[Event] = []

    @property
    def state(self):
        return fold(self.case, self.events)

    def command(self, command: CommandType) -> Event:
        admit(self.case, self.state, command, ENVIRONMENT)
        seq = len(self.events) + 1
        event_id = f"event-{seq:04d}-0000"
        at = START + timedelta(minutes=seq)
        kind, payload = event_for(self.case, self.state, command, RUNNER, ENVIRONMENT, event_id, at)
        event = Event(id=event_id, seq=seq, kind=kind, payload=payload, created_at=at)
        self.events.append(event)
        return event

    def run(self, check: str):
        self.command(RunCheck(kind="run", check=check))
        return self.state.runs[-1]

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
    assert run.command == ["python3", "-I", "check.py"]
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
    assert record["observation"]["provenance"] == "recorded execution"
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
    assert reproduction_payload(kept, RUNNER)["reproduced"] is True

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
    reproduction = reproduction_payload(tampered, RUNNER)
    assert reproduction["reproduced"] is False
    assert "versions.proposed.worker: recorded 'cancelled', observed 'still waiting'" in reproduction["differences"]
