from __future__ import annotations

import ast
from typing import Annotated, Literal

from pydantic import Field, NonNegativeInt

from app.cases.model import CaseLogic, Observation, Reading, VersionModel, version_schema
from app.source_policy import SourcePolicy


POLICY = SourcePolicy(
    function="run_request",
    parameters=("worker", "audit"),
    asynchronous=True,
    extra_nodes=(ast.AsyncFunctionDef, ast.Await, ast.Try, ast.ExceptHandler),
    attributes=frozenset(
        {
            "CancelledError",
            "append",
            "cancel",
            "cancelled",
            "cancelling",
            "create_task",
            "done",
            "exception",
            "gather",
            "generate",
            "result",
            "shield",
            "sleep",
            "wait",
            "wait_for",
        }
    ),
    keywords=frozenset({"return_exceptions", "timeout"}),
)

WorkerState = Literal["not started", "cancelled", "failed", "completed", "cancellation pending", "still waiting"]
TraceEntry = str | int | float | bool | None


class Cleanup(VersionModel):
    tasks_cancelled: NonNegativeInt
    tasks_still_pending: NonNegativeInt


class ObservedRequest(VersionModel):
    status: Literal["observed"]
    worker_at_request_end: WorkerState
    worker: WorkerState
    worker_received_cancellation: bool
    tasks_alive_before_cleanup: NonNegativeInt
    trace_before_cleanup: list[TraceEntry]
    cleanup: Cleanup


class CancelledRequest(ObservedRequest):
    request: Literal["cancelled"]


class RaisedRequest(ObservedRequest):
    request: Literal["raised"]
    error: str


class CompletedRequest(ObservedRequest):
    request: Literal["completed"]
    value: str


ObservedVersion = Annotated[CancelledRequest | RaisedRequest | CompletedRequest, Field(discriminator="request")]

WORKER_PHRASES = {
    "still waiting": "Still waiting",
    "cancelled": "Cancelled",
    "cancellation pending": "Cancellation requested, not yet delivered",
    "completed": "Completed",
    "not started": "Never started",
    "failed": "Failed",
}


def worker_phrase(state: object) -> str:
    return WORKER_PHRASES.get(str(state), str(state))


def request_phrase(version: Observation) -> str:
    match version.get("request"):
        case "cancelled":
            return "Cancelled"
        case "raised":
            return f"Raised {version['error']}"
        case _:
            return f"Returned “{version.get('value')}”"


def rows(version: Observation) -> list[tuple[str, str]]:
    return [
        ("Request", request_phrase(version)),
        ("Worker when the request finished", worker_phrase(version["worker_at_request_end"])),
        ("Worker at inspection, before cleanup", worker_phrase(version["worker"])),
    ]


def trace(version: Observation) -> list[str]:
    entries = version["trace_before_cleanup"]
    cleanup = version["cleanup"]
    assert isinstance(entries, list) and isinstance(cleanup, dict)
    alive = version["tasks_alive_before_cleanup"]
    return [
        *(str(entry) for entry in entries),
        f"{alive} task(s) alive before cleanup · cleanup cancelled {cleanup['tasks_cancelled']}, "
        f"{cleanup['tasks_still_pending']} left pending",
    ]


def interpret(check: str, proposed: Observation) -> Reading:
    if proposed.get("request") == "raised":
        return Reading(
            "unresolved",
            f"The proposed request raised {proposed['error']} before cancellation could be observed.",
            "no_bearing",
        )
    if check == "normal":
        return Reading("unresolved", "This check never cancels the request, so it cannot settle the question.", "no_bearing")
    if proposed.get("request") != "cancelled":
        return Reading("unresolved", "The request finished before it could be cancelled.", "no_bearing")
    state = proposed.get("worker_at_request_end")
    if state == "cancelled":
        return Reading("supported", "The worker was cancelled before the request finished.", "meets")
    return Reading("contradicted", f"When the request finished, its worker was {state}.", "differs")


def regression_test(check: str, requirement: dict[str, str]) -> str:
    if check == "normal":
        return '''def test_request_returns_the_worker_answer():
    """Normal completion: the request returns what its worker produced."""
    result = asyncio.run(observe_version(SOURCES["proposed"], "normal"))
    assert result["status"] == "observed"
    assert result["value"] == "answer"
'''
    return f'''def test_cancelled_request_cancels_its_owned_worker():
    """{requirement["id"]}: {requirement["text"]}"""
    result = asyncio.run(observe_version(SOURCES["proposed"], "cancel"))
    assert result["status"] == "observed"
    assert result["request"] == "cancelled"
    assert result["worker_at_request_end"] == "cancelled"
'''


LOGIC = CaseLogic(
    policy=POLICY,
    interpret=interpret,
    compared_fields=("request", "value", "error", "worker_at_request_end", "worker"),
    rows=rows,
    trace=trace,
    regression_test=regression_test,
    versions=version_schema(ObservedVersion),
)
