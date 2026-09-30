import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.cases import find_case
from app.cases.model import sha256_text
from app.check_script import compose_script
from tests.support import native


CASE = find_case("inference-request-cancellation")
assert CASE is not None

TYPO_EDIT = """async def run_request(worker, audit):
    task = asyncio.create_task(worker.generate())
    try:
        return await asyncio.shield(tsk)
    except asyncio.CancelledError:
        audit.append("request cancelled")
        raise
"""

CANCEL_WITHOUT_AWAIT_EDIT = """async def run_request(worker, audit):
    task = asyncio.create_task(worker.generate())
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        task.cancel()
        audit.append("request cancelled")
        raise
"""

CANCEL_AND_AWAIT_EDIT = """async def run_request(worker, audit):
    task = asyncio.create_task(worker.generate())
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        audit.append("request cancelled")
        raise
"""

SWALLOWING_EDIT = """async def run_request(worker, audit):
    task = asyncio.create_task(worker.generate())
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.sleep(30)
"""


def run(check: str, proposed: str = CASE.proposed_source) -> dict:
    """The harness's printed observation, from native CPython."""
    sources = {"proposed": proposed, "comparison": CASE.base_source}
    result = native.execute(compose_script(CASE.harness_source, sources, check, None, CASE.regression_test(check)))
    assert result["kind"] == "exited" and result["exit_status"] == 0, result
    return json.loads(result["stdout"])


def completed(check: str, proposed: str = CASE.proposed_source) -> dict:
    return run(check, proposed)["versions"]


def test_sources_are_the_ones_the_design_brief_recorded():
    assert sha256_text(CASE.proposed_source) == "2a18e75b84dc25fac2ef0bf434321ce1e2eef8a3c7d7104376f221154e605e0d"
    assert sha256_text(CASE.base_source) == "dc91031bf9cdd96096d73494b0b3d1050ed4ab0f29a9bfa37557d8b8675bcc70"


def test_normal_completion_returns_the_answer_on_both_versions():
    versions = completed("normal")
    for name in ("proposed", "comparison"):
        assert versions[name]["status"] == "observed"
        assert versions[name]["request"] == "completed"
        assert versions[name]["value"] == "answer"
        assert versions[name]["worker"] == "completed"
        assert versions[name]["worker_received_cancellation"] is False


def test_cancellation_leaves_the_shielded_worker_waiting_and_reaches_the_awaited_one():
    versions = completed("cancel")
    proposed, comparison = versions["proposed"], versions["comparison"]
    assert proposed["request"] == "cancelled"
    assert proposed["worker_at_request_end"] == "still waiting"
    assert proposed["worker"] == "still waiting"
    assert proposed["worker_received_cancellation"] is False
    assert proposed["trace_before_cleanup"] == ["worker started", "request cancelled"]
    assert comparison["request"] == "cancelled"
    assert comparison["worker_at_request_end"] == "cancelled"
    assert comparison["worker"] == "cancelled"
    assert comparison["worker_received_cancellation"] is True
    assert comparison["trace_before_cleanup"] == ["worker started", "worker cancelled", "request cancelled"]


def test_the_surviving_worker_is_counted_then_cleaned_up():
    versions = completed("cancel")
    assert versions["proposed"]["tasks_alive_before_cleanup"] == 1
    assert versions["proposed"]["cleanup"] == {"tasks_cancelled": 1, "tasks_still_pending": 0}
    assert versions["comparison"]["tasks_alive_before_cleanup"] == 0
    assert versions["comparison"]["cleanup"]["tasks_still_pending"] == 0


def test_repeated_runs_observe_the_same_thing():
    assert completed("cancel") == completed("cancel")


def test_the_run_reports_the_interpreter_that_executed_it():
    assert run("normal")["environment"]["python"] == ".".join(map(str, sys.version_info[:3]))


def test_cancelling_without_awaiting_leaves_cancellation_pending_when_the_request_ends():
    proposed = completed("cancel", CANCEL_WITHOUT_AWAIT_EDIT)["proposed"]
    assert proposed["request"] == "cancelled"
    assert proposed["worker_at_request_end"] == "cancellation pending"
    assert proposed["worker"] == "cancelled"
    assert proposed["trace_before_cleanup"] == ["worker started", "request cancelled", "worker cancelled"]


def test_cancelling_and_awaiting_the_owned_worker_reaches_it_before_the_request_finishes():
    proposed = completed("cancel", CANCEL_AND_AWAIT_EDIT)["proposed"]
    assert proposed["request"] == "cancelled"
    assert proposed["worker_at_request_end"] == "cancelled"
    assert proposed["worker"] == "cancelled"
    assert proposed["worker_received_cancellation"] is True


def test_a_runtime_error_in_the_code_under_review_is_reported_on_that_version_only():
    versions = completed("cancel", TYPO_EDIT)
    assert versions["proposed"]["request"] == "raised"
    assert versions["proposed"]["error"] == "NameError: name 'tsk' is not defined"
    assert versions["comparison"]["worker"] == "cancelled"


def test_a_version_that_never_finishes_is_incomplete_within_its_bound():
    proposed = completed("cancel", SWALLOWING_EDIT)["proposed"]
    assert proposed == {"status": "incomplete", "reason": "did not finish within 2.0 s"}


def exported(tmp_path: Path, recorded: dict) -> Path:
    sources = {"proposed": CASE.proposed_source, "comparison": CASE.base_source}
    path = tmp_path / "licode_check.py"
    path.write_text(compose_script(CASE.harness_source, sources, "cancel", recorded, CASE.regression_test("cancel")))
    return path


def test_an_exported_check_reproduces_its_recorded_observation_standalone(tmp_path: Path):
    document = run("cancel")
    path = exported(tmp_path, document)
    process = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=30)
    assert process.returncode == 0, process.stderr
    assert json.loads(process.stdout)["versions"] == document["versions"]
    assert "Reproduced the recorded observation." in process.stderr


def test_an_exported_check_reports_an_observation_that_no_longer_matches(tmp_path: Path):
    tampered = run("cancel")
    tampered["versions"]["proposed"]["worker"] = "cancelled"
    path = exported(tmp_path, tampered)
    process = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=30)
    assert process.returncode == 1
    assert "versions.proposed.worker: recorded 'cancelled', observed 'still waiting'" in process.stderr


@pytest.mark.parametrize(("proposed", "passes"), [(CASE.proposed_source, False), (CANCEL_WITHOUT_AWAIT_EDIT, False), (CANCEL_AND_AWAIT_EDIT, True)])
def test_the_exported_regression_test_asserts_requirement_c1(tmp_path: Path, proposed: str, passes: bool):
    sources = {"proposed": proposed, "comparison": CASE.base_source}
    path = tmp_path / "test_licode_check.py"
    path.write_text(compose_script(CASE.harness_source, sources, "cancel", None, CASE.regression_test("cancel")))
    process = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(path)],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=tmp_path,
    )
    assert (process.returncode == 0) is passes, process.stdout
