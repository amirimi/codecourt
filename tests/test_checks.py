import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.cancellation_case import load_case
from app.checks import execute_check, reproduction_payload, retained_record
from app.evidence import current_environment
from app.investigation import Event, fold
from app.probe_runner import DEFAULT_LIMITS, ProbeRunner


CASE = load_case()
RUNNER = ProbeRunner(sys.executable, DEFAULT_LIMITS)
ENVIRONMENT = current_environment()
AT = datetime(2026, 9, 28, 12, 0, tzinfo=timezone.utc)


class Log:
    def __init__(self) -> None:
        self.events: list[Event] = []

    def append(self, kind: str, payload: dict) -> Event:
        event = Event(id=f"event-{len(self.events) + 1}", seq=len(self.events) + 1, kind=kind, payload=payload, created_at=AT)
        self.events.append(event)
        return event

    @property
    def state(self):
        return fold(self.events)

    def run(self, check: str):
        self.append("ran", execute_check(CASE, self.state, check, RUNNER, ENVIRONMENT))
        return self.state.runs[-1]

    def keep(self, run):
        record = retained_record(CASE, self.state, run, "check-0001-abcd", AT)
        self.append("kept", {"run": run.seq, "record": record})
        return self.state.kept[-1]


def test_a_run_records_what_it_executed_against_and_where():
    log = Log()
    log.append("predicted", {"expectation": "unsure", "confidence": None, "note": None})
    run = log.run("cancel")
    assert run.identity.snapshot == CASE.snapshot_identity(CASE.proposed_source)
    assert run.identity.fixture == CASE.fixture_identity
    assert run.identity.environment == ENVIRONMENT
    assert run.sources == {"proposed": CASE.proposed_source, "comparison": CASE.base_source}
    assert run.command == ["python3", "-I", "check.py"]
    assert run.outcome.versions["proposed"]["worker_at_request_end"] == "still waiting"


def test_a_kept_record_carries_claim_code_test_command_observation_interpretation_and_limits():
    log = Log()
    log.append("predicted", {"expectation": "keeps_running", "confidence": 2, "note": "shield protects it"})
    log.run("normal")
    cancel = log.run("cancel")
    log.append("revised", {"expectation": "keeps_running", "confidence": 4, "note": None, "after_run": cancel.seq})
    log.append("decided", {"decision": "request_changes", "note": "C1 is not met."})
    record = log.keep(cancel).record

    assert record["claim"]["text"] == CASE.claim
    assert record["requirement"]["id"] == "C1"
    assert record["prediction"]["label"] == "The worker keeps running"
    assert record["prediction"]["confidence_label"] == "Leaning"
    assert record["revisions"][0]["confidence_label"] == "Confident"
    assert record["snapshot"]["identity"] == cancel.identity.snapshot
    assert record["snapshot"]["edited"] is False
    assert record["test"]["check"] == "cancel"
    assert "worker_at_request_end" in record["test"]["regression_test"]
    assert record["observation"]["provenance"] == "recorded execution"
    assert record["observation"]["document"]["versions"]["comparison"]["worker"] == "cancelled"
    assert record["interpretation"]["status"] == "contradicted"
    assert record["interpretation"]["requirement"] == "differs"
    assert record["decision"]["label"] == "Request changes"
    assert any("provider" in limitation for limitation in record["limitations"])


def test_a_skipped_prediction_is_kept_as_an_absence_of_evidence():
    log = Log()
    log.append("prediction_skipped", {})
    record = log.keep(log.run("cancel")).record
    assert record["prediction"]["skipped"] is True
    assert "says nothing about prior expectation" in record["prediction"]["meaning"]


def test_a_kept_check_reproduces_its_recorded_observation():
    log = Log()
    log.append("prediction_skipped", {})
    kept = log.keep(log.run("cancel"))
    reproduction = reproduction_payload(kept, RUNNER)
    assert reproduction["reproduced"] is True
    assert reproduction["differences"] == []


def test_a_tampered_record_does_not_reproduce_and_says_where():
    log = Log()
    log.append("prediction_skipped", {})
    kept = log.keep(log.run("cancel"))
    script = kept.record["reproduction"]["script"].replace("'still waiting'", "'cancelled'", 2)
    tampered = type(kept)(kept.id, kept.seq, kept.run, {**kept.record, "reproduction": {**kept.record["reproduction"], "script": script}}, kept.at)
    reproduction = reproduction_payload(tampered, RUNNER)
    assert reproduction["reproduced"] is False
    assert "versions.proposed.worker: recorded 'cancelled', observed 'still waiting'" in reproduction["differences"]


def test_the_exported_file_reproduces_standalone(tmp_path: Path):
    log = Log()
    log.append("prediction_skipped", {})
    kept = log.keep(log.run("cancel"))
    path = tmp_path / kept.record["reproduction"]["file"]
    path.write_text(kept.record["reproduction"]["script"])
    process = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=30)
    assert process.returncode == 0, process.stderr
    assert json.loads(process.stdout)["versions"] == kept.record["observation"]["document"]["versions"]
