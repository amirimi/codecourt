"""The funnel: every function a build tables ends in one recorded stage with its reason, and `curator status` leads
with the count of each stage and reason across the latest attempt at each function, then one line per run. Records
written before stage paths were kept are read from their candidates and journeys."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from curator.domain.contracts import Usage
from curator.domain.outcome import Abstain
from curator.domain.runs import CandidateRecord, CaseRecord, FunctionTrace, JourneyRecord, RunManifest
from curator.services.build import BuildReport, Journey
from curator.services.funnel import FunctionReport, funnel_lines, status_lines, traces_of

MOMENT = datetime(2026, 11, 22, 7, 0, tzinfo=UTC)
USAGE = Usage(requests=1, bytes=1, input_tokens=1, output_tokens=1, seconds=1.0, sandbox_seconds=0.0, cost_usd=0.2, cache_read_tokens=0, cache_write_tokens=0, provider="anthropic")


def manifest(run: str, functions: tuple[str, ...], traces: tuple[FunctionTrace, ...] = (), candidates: tuple[CandidateRecord, ...] = (), journeys: tuple[JourneyRecord, ...] = (), cases: tuple[CaseRecord, ...] = (), command: str = "build", minutes: int = 0) -> RunManifest:
    return RunManifest(
        id=run, command=command, profile="psf-requests", functions=functions, mode="live", replays=None, started_at=MOMENT + timedelta(minutes=minutes), clock=None,
        policy_sha256="p" * 64, prompts_sha256="q" * 64, model="m", cap_usd=1.0, spent_usd=0.2, case_format=1, tree="t",
        candidates=candidates, journeys=journeys, cases=cases, requests=(), traces=traces,
    )


def journey_record(seed: str, outcome: str, stopped: str | None, reason: str) -> JourneyRecord:
    return JourneyRecord(seed=seed, family="lineage", outcome=outcome, reason=reason, stopped=stopped, stage=None, flags=(), decisions=(), beats=(), slots=(), gates=(), templated=(), review=())


def trace(function: str, stage: str, code: str, cases: tuple[str, ...] = ()) -> FunctionTrace:
    return FunctionTrace(function=function, stage=stage, code=code, reason=code, cost_usd=0.0, cases=cases)


def test_a_table_that_flipped_nothing_ends_the_function_at_the_table_with_its_reason():
    report = FunctionReport(function="f", barren="no_flip")
    found = report.trace()
    assert (found.stage, found.code) == ("table", "no_flip")
    assert found.reason == "no row changed its value at any change to the function"


def test_a_refused_seed_ends_at_the_seed_with_the_last_note():
    report = FunctionReport(function="f")
    report.note("a" * 40, "held", "1 rows flipped")
    report.note("a" * 40, "held", "it is the newest change to the function, so nothing later has run on it")
    found = report.trace()
    assert (found.stage, found.code, found.reason) == ("seed", "held", "it is the newest change to the function, so nothing later has run on it")


def test_a_build_that_stopped_ends_at_the_build_with_its_stop_and_cost():
    stopped = Journey(family="held", stopped=Abstain(reason="over_capacity", stage="distil", detail="too long"))
    report = FunctionReport(function="f", builds=[BuildReport(seed="s", function="f", journeys=[stopped], usage=USAGE)])
    found = report.trace()
    assert (found.stage, found.code, found.reason, found.cost_usd) == ("build", "over_capacity", "over_capacity at distil: too long", 0.2)


def test_records_from_before_stage_paths_are_read_from_their_candidates_and_journeys():
    old = manifest(
        "build-old",
        ("f", "g", "h", "k"),
        candidates=(
            CandidateRecord(function="g", subject="b" * 40, outcome="held", reason="it is the newest change"),
            CandidateRecord(function="h", subject="c" * 40, outcome="held", reason="seeded"),
            CandidateRecord(function="k", subject="d" * 40, outcome="fixed", reason="fixed by e"),
        ),
        journeys=(journey_record(f"seed_psf-requests_{'c' * 12}", "stopped", "over_capacity", "over_capacity at distil"), journey_record(f"seed_psf-requests_{'d' * 12}", "written", None, "every gate passed")),
    )
    stages = {found.function: (found.stage, found.code) for found in traces_of(old)}
    assert stages == {"f": ("table", "unrecorded"), "g": ("seed", "held"), "h": ("build", "over_capacity"), "k": ("written", "written")}


def test_the_funnel_counts_the_latest_attempt_at_each_function_and_the_challenges_delivered():
    first = manifest("build-1", ("f",), traces=(trace("f", "table", "no_flip"),))
    again = manifest("build-2", ("f", "g", "h"), traces=(trace("f", "written", "written", ("case-f",)), trace("g", "table", "unobserved"), trace("h", "build", "review_refused_twice")), minutes=5, command="run")
    delivery = manifest("deliver-1", (), candidates=(CandidateRecord(function=None, subject="case-f", outcome="delivered", reason="url"),), command="deliver", minutes=9)
    lines = funnel_lines((first, again, delivery))
    assert lines == [
        "Funnel over the latest attempt at 3 functions in 2 builds",
        "  table\t3 in, 2 on\tunobserved 1",
        "  seed\t2 in, 2 on",
        "  build\t2 in, 1 on\treview_refused_twice 1",
        "  written\t1 challenges, 1 delivered",
    ]


def test_status_leads_with_the_funnel_then_one_line_per_run():
    first = manifest("build-1", ("f",), traces=(trace("f", "table", "no_flip"),))
    lines = status_lines((first,), ())
    assert lines[0].startswith("Funnel over")
    assert lines[-1] == "build-1\tbuild\tlive\t2026-11-22T07:00:00+00:00\t0.2000 US dollars\t0 written"
