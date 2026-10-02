import base64
import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.cases import find_case
from app.cases.model import sha256_text
from app.check_script import compose_script, observation_document
from app.execution import (
    BROWSER_LIMITS,
    Completed,
    Crashed,
    Execution,
    ExecutionRejected,
    Exited,
    Failure,
    TimedOut,
    admit_execution,
    reported,
    with_clean_exit,
)
from app.runtime import NATIVE_RUNTIME, Environment, frame_document, frame_policy, pinned_environment, pinned_runtime
from tests.support import native


CANCELLATION = find_case("inference-request-cancellation")
TENANT = find_case("tenant-profile-cache")
assert CANCELLATION is not None and TENANT is not None
ENVIRONMENT = pinned_environment()


def script_for(case, check: str, proposed: str | None = None) -> str:
    sources = {"proposed": proposed or case.proposed_source, "comparison": case.base_source}
    return compose_script(case.harness_source, sources, check, None, case.regression_test(check))


def observed(case, check: str) -> dict:
    return json.loads(native.execution(script_for(case, check))["result"]["stdout"])


def submission(script: str, result: dict, runtime: dict | None = None) -> Execution:
    return Execution.model_validate(
        {
            "script_sha256": sha256_text(script),
            "runtime": runtime or pinned_runtime().record(),
            "duration_ms": 40,
            "result": result,
        }
    )


def exited(document: dict | str, status: int = 0, stderr: str = "") -> dict:
    if isinstance(document, str):
        stdout = document
    else:
        stdout = json.dumps(document)
    return {"kind": "exited", "exit_status": status, "stdout": stdout, "stderr": stderr}


def test_the_pinned_runtime_is_the_manifests_pyodide():
    runtime = pinned_runtime()
    assert (runtime.name, runtime.version, runtime.python, runtime.platform) == ("pyodide", "314.0.7", "3.14.2", "emscripten")
    assert runtime.label == "Pyodide 314.0.7 (CPython 3.14.2)"
    assert ENVIRONMENT.label == "Pyodide 314.0.7 (CPython 3.14.2)"
    assert ENVIRONMENT.place == "in your browser"


def test_an_environment_recorded_before_the_browser_runtime_is_a_native_server_one():
    legacy = Environment.from_record({"implementation": "CPython", "python": "3.12.3", "platform": "linux"})
    assert legacy.runtime == NATIVE_RUNTIME
    assert legacy.label == "CPython 3.12.3"
    assert legacy.place == "on the LiCode server"
    assert Environment.from_record(ENVIRONMENT.record()) == ENVIRONMENT


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (exited({"versions": {}}, 0), Completed(document={"versions": {}}, exit_status=0, stderr="")),
        (exited({"versions": {}}, 3), Completed(document={"versions": {}}, exit_status=3, stderr="")),
        (
            exited("Traceback", 1, "boom"),
            Failure("exit_status", "The check exited with status 1 without printing an observation.", 1, "boom"),
        ),
        (exited("", 0), Failure("invalid_output", "The check exited without printing an observation.", 0, "")),
        ({"kind": "timed_out"}, Failure("timeout", "The check did not exit within 10 s and was stopped.", None, "")),
        (
            {"kind": "crashed", "detail": "out of memory"},
            Failure("runtime_error", "Python stopped in your browser before the check finished: out of memory", None, ""),
        ),
    ],
)
def test_a_reported_result_reads_as_the_server_runner_read_a_finished_process(result, expected):
    parsed = Execution.model_validate(
        {"script_sha256": "0" * 64, "runtime": pinned_runtime().record(), "duration_ms": 1, "result": result}
    )
    assert reported(parsed.result) == expected


def test_a_check_run_must_exit_cleanly_to_count_as_completed():
    outcome = with_clean_exit(Completed(document={"versions": {}}, exit_status=2, stderr="late"))
    assert outcome == Failure("exit_status", "The check printed an observation but exited with status 2.", 2, "late")


def test_the_browser_limits_are_the_shared_limits_file():
    shared = json.loads((Path(__file__).parent.parent / "frontend" / "runtime" / "limits.json").read_text())
    assert shared == {"wall_clock_seconds": 10, "output_bytes": 16_384}
    assert BROWSER_LIMITS == shared


def test_output_beyond_the_cap_is_refused_before_anything_reads_it():
    with pytest.raises(ValidationError):
        submission("x", exited("a" * 16_385))
    with pytest.raises(ValidationError):
        submission("x", {"kind": "exited", "exit_status": 0, "stdout": "", "stderr": "b" * 16_385})
    with pytest.raises(ValidationError):
        submission("x", {"kind": "crashed", "detail": "c" * 1_025})
    with pytest.raises(ValidationError):
        submission("x", {"kind": "exited", "exit_status": 0, "stdout": "", "stderr": "", "extra": 1})
    submission("x", exited("a" * 16_384))


def test_deeply_nested_stdout_is_output_without_an_observation():
    nested = "[" * 16_000
    assert observation_document(nested) is None
    script = script_for(CANCELLATION, "cancel")
    outcome = admit_execution(CANCELLATION, "cancel", submission(script, exited(nested)), sha256_text(script), ENVIRONMENT)
    assert outcome == Failure("invalid_output", "The check exited without printing an observation.", 0, "")


def test_a_script_other_than_the_one_composed_is_refused():
    script = script_for(CANCELLATION, "cancel")
    execution = submission(script + "\n# edited in the browser\n", exited(observed(CANCELLATION, "cancel")))
    with pytest.raises(ExecutionRejected) as refused:
        admit_execution(CANCELLATION, "cancel", execution, sha256_text(script), ENVIRONMENT)
    assert refused.value.code == "script_mismatch"
    assert refused.value.status == 409


def test_a_runtime_other_than_the_pinned_one_is_refused():
    script = script_for(CANCELLATION, "cancel")
    other = {**pinned_runtime().record(), "version": "314.0.6"}
    execution = submission(script, exited(observed(CANCELLATION, "cancel")), other)
    with pytest.raises(ExecutionRejected) as refused:
        admit_execution(CANCELLATION, "cancel", execution, sha256_text(script), ENVIRONMENT)
    assert refused.value.code == "runtime_mismatch"
    assert refused.value.status == 409


@pytest.mark.parametrize(("case", "check"), [(CANCELLATION, "normal"), (CANCELLATION, "cancel"), (TENANT, "repeat"), (TENANT, "two_tenants")])
def test_every_authored_observation_passes_its_cases_schema(case, check):
    script = script_for(case, check)
    document = observed(case, check)
    outcome = admit_execution(case, check, submission(script, exited(document)), sha256_text(script), ENVIRONMENT)
    assert outcome == Completed(document=document, exit_status=0, stderr="")


def malformed_cancellation(document: dict) -> list[dict]:
    proposed = document["versions"]["proposed"]
    return [
        {**document, "check": "normal"},
        {**document, "environment": {"implementation": "CPython", "python": "3.12.3", "platform": "linux"}},
        {**document, "versions": {**document["versions"], "third": proposed}},
        {**document, "extra": True},
        {**document, "versions": {**document["versions"], "proposed": {**proposed, "worker": "asleep"}}},
        {**document, "versions": {**document["versions"], "proposed": {**proposed, "worker_received_cancellation": "no"}}},
        {**document, "versions": {**document["versions"], "proposed": {**proposed, "tasks_alive_before_cleanup": -1}}},
        {**document, "versions": {**document["versions"], "proposed": {**proposed, "trace_before_cleanup": [{"x": 1}]}}},
        {**document, "versions": {**document["versions"], "proposed": {**proposed, "value": "answer"}}},
        {**document, "versions": {**document["versions"], "proposed": {"status": "unknown"}}},
        {**document, "versions": {**document["versions"], "proposed": {"status": "incomplete"}}},
    ]


def test_a_cancellation_observation_outside_the_schema_is_malformed():
    script = script_for(CANCELLATION, "cancel")
    for document in malformed_cancellation(observed(CANCELLATION, "cancel")):
        with pytest.raises(ExecutionRejected) as refused:
            admit_execution(CANCELLATION, "cancel", submission(script, exited(document)), sha256_text(script), ENVIRONMENT)
        assert refused.value.code == "malformed_observation", document
        assert refused.value.status == 422


def test_a_tenant_observation_outside_the_schema_is_malformed():
    script = script_for(TENANT, "two_tenants")
    document = observed(TENANT, "two_tenants")
    proposed = document["versions"]["proposed"]
    answer = proposed["responses"][0]
    for bad in (
        {**proposed, "responses": [{**answer, "raised": "KeyError: 7"}]},
        {**proposed, "responses": [{**answer, "user": "7"}]},
        {**proposed, "store_loads": [7]},
        {**proposed, "cache_keys": None},
    ):
        broken = {**document, "versions": {**document["versions"], "proposed": bad}}
        with pytest.raises(ExecutionRejected) as refused:
            admit_execution(TENANT, "two_tenants", submission(script, exited(broken)), sha256_text(script), ENVIRONMENT)
        assert refused.value.code == "malformed_observation", bad


def test_a_timed_out_or_crashed_run_needs_no_observation():
    script = script_for(CANCELLATION, "cancel")
    for result in ({"kind": "timed_out"}, {"kind": "crashed", "detail": "Worker stopped"}):
        outcome = admit_execution(CANCELLATION, "cancel", submission(script, result), sha256_text(script), ENVIRONMENT)
        assert isinstance(outcome, Failure)


def test_the_frame_policy_allows_exactly_its_own_script_and_no_network():
    script = "parent.postMessage({type: 'ready'}, '*')"
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = frame_policy(script)
    assert policy == (
        "sandbox allow-scripts; default-src 'none'; "
        f"script-src 'sha256-{digest}' blob: 'wasm-unsafe-eval'; worker-src blob:; connect-src blob:; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
    )
    assert f"<script>{script}</script>" in frame_document(script)
    with pytest.raises(AssertionError):
        frame_document("</script><script>alert(1)")
