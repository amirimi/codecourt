"""`curator status --bar` on hand-built records: the repeatable line fails only on what code decides, and the
delivered, responses, editorial flags, reproducible, cost and cache lines read the run records of what was delivered."""

from datetime import UTC, datetime, timedelta

from curator.domain.bar import bar
from curator.domain.contracts import Usage
from curator.domain.evals import EvalAttempt, EvalBuild, EvalInputs, report_of
from curator.domain.runs import BeatRecord, CandidateRecord, CaseRecord, CitationRecord, DecisionRecord, GateRecord, ModelCall, RunManifest
from tests.test_compare import ACCEPT, CUT, KEEP, NARROWER, RESPONSE, journey

POLICY, PROMPTS = "p" * 64, "q" * 64
MOMENT = datetime(2026, 11, 22, tzinfo=UTC)
INPUTS = EvalInputs(source="build-1", runs=3, live=True, policy_sha256=POLICY, prompts_sha256=PROMPTS, model="m")


def eval_of(*records, attempt: int = 1):
    builds = tuple(EvalBuild(build=number, attempt=attempt, state="complete", detail="", run=f"build-{number}", spent_usd=0.1, stages=(), journeys=(record,), misses=()) for number, record in enumerate(records, start=1))
    return report_of("eval-2", MOMENT, INPUTS, builds, (EvalAttempt(attempt=1, builds=(1, 2, 3), cap_usd=0.75, spent_usd=0.3),))


def repeatable(*records, attempt: int = 1):
    found = bar((eval_of(*records, attempt=attempt),), (), POLICY, PROMPTS)
    return next(line for line in found if line.measure == "Repeatable")


def test_repeatable_fails_on_a_changed_outcome_option_role_kept_hunk_or_beat():
    base = journey()
    changed = (
        journey(outcome="stopped", stopped="review_refused_twice"),
        journey(decisions=(DecisionRecord(cut=CUT, options=(ACCEPT, KEEP)),)),
        journey(decisions=(DecisionRecord(cut=CUT, options=(ACCEPT, KEEP, NARROWER.model_copy(update={"hunks": (1,)}))),)),
        journey(beats=(BeatRecord(id=f"{CUT}:entry", phase="entry", event=None),)),
    )
    for found in changed:
        assert not repeatable(base, base, found).met, found


def test_repeatable_holds_through_changed_claims_cited_versions_templated_slots_gates_and_flags():
    base = journey()
    response = RESPONSE.model_copy(update={"claims": ("claim_c",), "citations": (CitationRecord(version="av_other", start=1, end=2),)})
    changed = journey(
        slots=tuple(response if slot.name == RESPONSE.name else slot for slot in base.slots),
        templated=("accept.response",),
        gates=(GateRecord(id="P1", passed=False), GateRecord(id="T5", passed=True)),
        flags=(),
    )
    assert repeatable(base, base, changed).met


def test_repeatable_fails_on_a_build_that_needed_a_second_attempt_or_no_live_eval_on_the_current_inputs():
    base = journey()
    assert not repeatable(base, base, base, attempt=2).met
    stale = bar((eval_of(base, base, base),), (), "other" * 13, PROMPTS)
    assert not next(line for line in stale if line.measure == "Repeatable").met


def build_manifest(run: str, profile: str, key: str, templated: tuple[str, ...] = (), flags: tuple[str, ...] = (), requests: tuple[ModelCall, ...] = (), command: str = "build", replays: str | None = None) -> RunManifest:
    return RunManifest(
        id=run, command=command, profile=profile, functions=("f",), mode="live", replays=replays, started_at=MOMENT, clock=None,
        policy_sha256=POLICY, prompts_sha256=PROMPTS, model="m", cap_usd=1.0, spent_usd=0.4, case_format=1, tree="t",
        candidates=(), journeys=(), cases=(CaseRecord(key=key, files={"case.yaml": "a" * 64}, templated=templated, flags=flags),), requests=requests,
    )


def delivery(*keys: str) -> RunManifest:
    return RunManifest(
        id="deliver-1", command="deliver", profile=None, functions=(), mode="live", replays=None, started_at=MOMENT, clock=None,
        policy_sha256=POLICY, prompts_sha256=PROMPTS, model="m", cap_usd=0.0, spent_usd=0.0, case_format=1, tree="t",
        candidates=tuple(CandidateRecord(function=None, subject=key, outcome="delivered", reason="delivered") for key in keys), journeys=(), cases=(), requests=(),
    )


def proving(**extra) -> tuple[RunManifest, ...]:
    builds = (build_manifest("build-a", "pypa-packaging", "packaging-1"), build_manifest("build-b", "psf-requests", "requests-1"), build_manifest("build-c", "psf-requests", "requests-2"))
    replays = tuple(build_manifest(f"replay-{manifest.id}", manifest.profile or "", manifest.cases[0].key, command="replay", replays=manifest.id) for manifest in builds)
    return (*builds, *replays, delivery("packaging-1", "requests-1", "requests-2"))


def lines(manifests: tuple[RunManifest, ...]) -> dict[str, bool]:
    base = journey()
    return {line.measure: line.met for line in bar((eval_of(base, base, base),), manifests, POLICY, PROMPTS)}


def test_three_delivered_challenges_from_two_repositories_that_replay_meet_every_line():
    assert lines(proving()) == {"Repeatable": True, "Delivered": True, "Responses": True, "Editorial flags": True, "Reproducible": True, "Cost": True, "Cache": True}


def test_two_delivered_challenges_or_one_repository_fail_the_delivered_line():
    builds = proving()
    assert not lines(tuple(manifest for manifest in builds if manifest.command != "deliver") + (delivery("packaging-1", "requests-1"),))["Delivered"]
    one = tuple(manifest.model_copy(update={"profile": "psf-requests"}) if manifest.command != "deliver" else manifest for manifest in builds)
    assert not lines(one)["Delivered"]


def test_a_templated_response_an_open_flag_or_a_missing_replay_fail_their_lines():
    builds = list(proving())
    builds[0] = build_manifest("build-a", "pypa-packaging", "packaging-1", templated=("accept.response",), flags=("answer_given_away",))
    found = lines(tuple(builds))
    assert not found["Responses"] and not found["Editorial flags"]
    without = tuple(manifest for manifest in proving() if manifest.id != "replay-build-a")
    assert not lines(without)["Reproducible"]


def test_a_cache_miss_whose_prefix_changed_fails_the_cache_line():
    usage = Usage(requests=1, bytes=1, input_tokens=10, output_tokens=1, seconds=1.0, sandbox_seconds=0.0, cost_usd=0.01, cache_read_tokens=0, cache_write_tokens=5000, provider="anthropic")
    first = ModelCall(stage="reveal", block="reveal c1 lineage", prefix_sha256="a" * 64, started_at=MOMENT, answered=True, usage=usage)
    second = first.model_copy(update={"prefix_sha256": "b" * 64, "started_at": MOMENT + timedelta(seconds=30)})
    builds = list(proving())
    builds[0] = build_manifest("build-a", "pypa-packaging", "packaging-1", requests=(first, second))
    assert not lines(tuple(builds))["Cache"]
