"""The model's usage limit ends every command that builds with a record of what it did and the time the limit resets,
and an eval keeps its finished builds for `--complete`."""

from datetime import UTC, datetime
from pathlib import Path

from curator.adapters.store import FileStore
from curator.commands.build import MODEL_LIMITED_EXIT, build_one
from curator.commands.evals import eval_exit
from curator.domain.contracts import Usage
from curator.domain.evals import EvalInputs
from curator.domain.runs import ModelCall, RunManifest
from curator.services.eval import BuildRun, EvalPlan, complete_eval, eval_lines, run_eval
from curator.services.funnel import FunctionReport
from curator.services.ports import ModelLimited

CREATED = datetime(2026, 12, 26, tzinfo=UTC)
USAGE = Usage(requests=1, bytes=0, input_tokens=10, output_tokens=10, seconds=1.0, sandbox_seconds=0.0, cost_usd=0.05)


def limited_report() -> FunctionReport:
    raise ModelLimited("4:20am")


def test_one_function_s_build_ends_at_the_usage_limit_with_its_reset_time():
    ran = build_one("a.py::one", limited_report)
    assert ran.reports == () and ran.limited == "4:20am"
    assert [(record.function, record.outcome) for record in ran.paused] == [("a.py::one", "model_limited")]


def test_one_function_s_build_that_finishes_is_its_report():
    ran = build_one("a.py::one", lambda: FunctionReport(function="a.py::one", barren="no_flip"))
    assert [report.function for report in ran.reports] == ["a.py::one"] and ran.limited is None and ran.paused == ()


def manifest(store: FileStore, run: str) -> RunManifest:
    return RunManifest(id=run, command="build", profile="p", functions=("f",), mode="live_model", replays=None, started_at=CREATED, clock=CREATED, policy_sha256="p", prompts_sha256="q", model="m", cap_usd=1.0, spent_usd=0.05, case_format=1, tree=store.put_object(b"{}"), candidates=(), journeys=(), cases=(), requests=())


def plan_over(tmp_path: Path, limited_at: int | None, built: list[int]) -> EvalPlan:
    source = FileStore(tmp_path / "store")

    def builder(number: int, store: FileStore, tree: Path, cap: float) -> BuildRun:
        built.append(number)
        run = f"build-{number}"
        store.record_call(run, ModelCall(stage="frame", block="frame", prefix_sha256="a", started_at=CREATED, answered=True, usage=USAGE, route="claude-code"))
        if number == limited_at:
            return BuildRun(run=run, manifest=None, missed=None, limited="4:20am")
        return BuildRun(run=run, manifest=manifest(store, run), missed=None, limited=None)

    inputs = EvalInputs(source="s", runs=3, live=True, policy_sha256="p", prompts_sha256="q", model="m")
    return EvalPlan(source=source, original=manifest(source, "s"), inputs=inputs, builder=builder, reports=tmp_path / "reports")


def test_an_eval_keeps_its_finished_builds_starts_none_after_the_limit_and_completes_the_rest_later(tmp_path):
    built: list[int] = []
    report = run_eval(plan_over(tmp_path, 2, built), "eval-1", 3.0, CREATED)
    assert built == [1, 2]
    assert [build.state for build in report.builds] == ["complete", "model_limited", "model_limited"]
    assert "4:20am" in report.builds[1].detail and "not started" in report.builds[2].detail
    assert report.spent_usd == 0.1 and eval_exit(report) == MODEL_LIMITED_EXIT
    assert FileStore(tmp_path / "store").eval_report("eval-1") == report
    assert any("model_limited" in line and "4:20am" in line for line in eval_lines(report))
    rest: list[int] = []
    completed = complete_eval(plan_over(tmp_path, None, rest), report, 2.0)
    assert rest == [2, 3] and [build.state for build in completed.builds] == ["complete"] * 3
    assert eval_exit(completed) == 0
