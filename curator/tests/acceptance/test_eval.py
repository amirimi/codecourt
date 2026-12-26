"""`curator eval` on the reference build, offline: three replayed builds agree at no cost, a stub model that differs
by build makes the report name each difference and its build, `--complete` reruns only the incomplete builds at a new
spend, and `--against` sets two evals side by side."""

import json
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from curator.adapters.codecourt_contract import Checkout
from curator.adapters.store import CODECOURT_ENVIRONMENT, FileStore, is_model_reply
from curator.cli import main
from curator.commands.evals import current_inputs, eval_builder
from curator.domain.evals import EvalReport
from curator.domain.policy import load_policy, model_policy_sha256
from curator.domain.families import REGISTRY
from curator.adapters.package_data import policy_file
from curator.domain.runs import RunManifest
from curator.services.eval import BuildRun, EvalPlan, run_eval
from curator.services.ports import ModelLimited, ModelOutputInvalid
from curator.services.reference import REFERENCE, reference_tree
from tests.acceptance.test_reference_build import FROZEN
from tests.stub_model import FrozenReplies, Edit, unchanged

CREATED = datetime(2026, 11, 21, tzinfo=UTC)
DROPPED = "keep_existing"


@dataclass(frozen=True)
class Source:
    store: FileStore
    run: RunManifest
    codecourt: Checkout
    reports: Path


def replies(store: FileStore) -> int:
    return sum(1 for path in (store.root / "runs").glob("*/jobs/*.json") if is_model_reply(path))


@pytest.fixture(scope="module")
def source(tmp_path_factory, codecourt, codecourt_python) -> Source:
    root = tmp_path_factory.mktemp("eval")
    store = FileStore(root / "store")
    shutil.copytree(FROZEN, store.root)
    (store.root / CODECOURT_ENVIRONMENT).symlink_to(codecourt_python.parent.parent, target_is_directory=True)
    tree = reference_tree(codecourt.fixtures(), root / "fixtures")
    assert main(["--store", str(store.root), "build", REFERENCE.profile, REFERENCE.function, "--tree", str(tree), "--codecourt", str(codecourt.root)]) == 0
    (run,) = store.manifests()
    return Source(store=store, run=run, codecourt=codecourt, reports=root / "reports")


@pytest.fixture(scope="module")
def replayed(source) -> EvalReport:
    code = main(["--store", str(source.store.root), "eval", source.run.id, "--runs", "3", "--codecourt", str(source.codecourt.root), "--reports", str(source.reports)])
    assert code == 0
    (report,) = source.store.eval_reports()
    return report


def forged(source: Source, report: EvalReport, suffix: str, update: dict) -> EvalReport:
    copy = report.model_copy(update={"id": f"{report.id}-{suffix}", **update})
    source.store.write_eval(copy)
    return copy


def eval_main(source: Source, *arguments: str) -> int:
    return main(["--store", str(source.store.root), "eval", *arguments, "--codecourt", str(source.codecourt.root), "--reports", str(source.reports)])


def test_three_replayed_builds_keep_the_replies_cost_nothing_and_agree(source, replayed):
    assert replayed.comparison.verdict == "agree" and replayed.comparison.compared == (1, 2, 3)
    assert [build.state for build in replayed.builds] == ["complete"] * 3
    assert replayed.spent_usd == 0 and all(build.spent_usd == 0 for build in replayed.builds)
    for number in (1, 2, 3):
        copy = FileStore(source.store.root / "evals" / replayed.id / f"build-{number}" / "attempt-1" / "store")
        assert replies(copy) == replies(source.store)
    assert json.loads((source.reports / f"{replayed.id}.json").read_text()) == json.loads(source.store.eval_path(replayed.id).read_text())


def test_status_prints_the_eval_with_its_verdict(source, replayed, capsys):
    assert main(["--store", str(source.store.root), "status", replayed.id]) == 0
    assert capsys.readouterr().out.startswith(f"{replayed.id}\teval\tagree\t3 builds of {source.run.id}, replayed")


def without_option(role: str) -> Edit:
    def edit(stage: str, raw: str) -> str:
        if stage != "frame":
            return raw
        answer = json.loads(raw)
        answer["options"] = [option for option in answer["options"] if option["role"] != role]
        return json.dumps(answer)

    return edit


def with_claim_swapped(role: str, old: int, new: int) -> Edit:
    def edit(stage: str, raw: str) -> str:
        if stage != "reveal":
            return raw
        answer = json.loads(raw)
        for response in answer["responses"]:
            if response["role"] == role:
                for sentence in response["sentences"]:
                    sentence["claims"] = [new if claim == old else claim for claim in sentence["claims"]]
        return json.dumps(answer)

    return edit


def test_a_stub_model_that_differs_by_build_makes_the_report_name_each_difference_and_its_build(source, tmp_path):
    policy = load_policy(policy_file(), REGISTRY)
    edits: dict[int, Edit] = {1: unchanged, 2: without_option(DROPPED), 3: with_claim_swapped("accept", 40, 39)}

    def builder(number: int, store: FileStore, tree: Path, cap: float) -> BuildRun:
        stub = FrozenReplies(source=FileStore(FROZEN), model_policy_sha256=model_policy_sha256(policy), model_id=policy.model.id, edit=edits[number])
        return eval_builder(source.codecourt, policy, source.run, stub)(number, store, tree, cap)

    plan = EvalPlan(source=source.store, original=source.run, inputs=current_inputs(source.run.id, 3, True, policy), builder=builder, reports=tmp_path)
    report = run_eval(plan, "eval-self-test", 0.75, CREATED)
    for number in (1, 2, 3):
        copy = FileStore(source.store.root / "evals" / report.id / f"build-{number}" / "attempt-1" / "store")
        assert all(path.parent.parent.name == report.builds[number - 1].run for path in copy.root.glob("runs/*/jobs/*.json") if is_model_reply(path))
    assert report.comparison.verdict == "disagree"
    second = [(difference.field, difference.kind) for difference in report.comparison.differences if difference.build == 2]
    third = [(difference.field, difference.kind, difference.baseline, difference.found) for difference in report.comparison.differences if difference.build == 3]
    assert ("outcome", "changed") in second and ("decisions", "removed") in second
    assert {(field, kind) for field, kind, _, _ in third} == {("slot option:accept.response claims", "added"), ("slot option:accept.response claims", "removed")}
    assert report.spent_usd > 0 and report.attempts[0].cap_usd == 0.75


def raising(at: str, failed: Exception) -> Edit:
    def edit(stage: str, raw: str) -> str:
        if stage == at:
            raise failed
        return raw

    return edit


def test_a_build_the_usage_limit_stops_partway_keeps_its_spend_and_the_eval_starts_no_other(source, tmp_path):
    policy = load_policy(policy_file(), REGISTRY)
    edits: dict[int, Edit] = {1: raising("editorial", ModelOutputInvalid("the editorial stage passed its 60 seconds", "timed_out")), 2: raising("reveal", ModelLimited("4:20am"))}

    def builder(number: int, store: FileStore, tree: Path, cap: float) -> BuildRun:
        stub = FrozenReplies(source=FileStore(FROZEN), model_policy_sha256=model_policy_sha256(policy), model_id=policy.model.id, edit=edits[number])
        return eval_builder(source.codecourt, policy, source.run, stub)(number, store, tree, cap)

    plan = EvalPlan(source=source.store, original=source.run, inputs=current_inputs(source.run.id, 3, True, policy), builder=builder, reports=tmp_path)
    report = run_eval(plan, "eval-limited", 0.75, CREATED)
    unread, limited, unstarted = report.builds
    assert [build.state for build in report.builds] == ["complete", "model_limited", "model_limited"]
    assert [(journey.outcome, journey.stopped, journey.stage) for journey in unread.journeys] == [("stopped", "editorial_unread", "editorial")]
    assert any(stage.stage == "editorial:possibly_billed" and stage.cost_usd > 0 for stage in unread.stages)
    assert limited.detail == "the model's usage limit is reached until 4:20am" and limited.run is not None and limited.spent_usd > 0
    assert unstarted.run is None and unstarted.detail.startswith("not started")


def test_complete_refuses_without_a_spend(source, replayed, capsys):
    assert eval_main(source, "--complete", replayed.id) == 2
    assert "give it --spend" in capsys.readouterr().err


def test_complete_refuses_an_eval_built_in_another_configuration(source, replayed, capsys):
    other = forged(source, replayed, "other-model", {"inputs": replayed.inputs.model_copy(update={"model": "another/model"})})
    assert eval_main(source, "--complete", other.id, "--spend", "0.5") == 2
    assert "built in another configuration: the model is now" in capsys.readouterr().err


def test_complete_reruns_only_the_incomplete_builds_and_records_each_attempt(source, replayed):
    missed = replayed.builds[1].model_copy(update={"state": "store_miss", "detail": "no recorded GET of a pull request", "journeys": ()})
    incomplete = forged(source, replayed, "missed", {"builds": (replayed.builds[0], missed, replayed.builds[2])})
    assert eval_main(source, "--complete", incomplete.id, "--spend", "0.5") == 0
    completed = source.store.eval_report(incomplete.id)
    assert completed is not None and completed.comparison.verdict == "agree"
    assert [(build.build, build.attempt) for build in completed.builds] == [(1, 1), (2, 2), (3, 1)]
    assert completed.builds[0].run == replayed.builds[0].run and completed.builds[2].run == replayed.builds[2].run
    assert [(attempt.attempt, attempt.builds, attempt.cap_usd) for attempt in completed.attempts] == [(1, (1, 2, 3), replayed.attempts[0].cap_usd), (2, (2,), 0.5)]
    assert completed.spent_usd == sum(attempt.spent_usd for attempt in completed.attempts)


def test_against_marks_each_field_and_names_the_inputs_that_differ(source, replayed, capsys):
    builds = tuple(
        build.model_copy(update={"journeys": tuple(journey.model_copy(update={"decisions": tuple(decision.model_copy(update={"options": tuple(option for option in decision.options if option.role != DROPPED)}) for decision in journey.decisions)}) for journey in build.journeys)})
        for build in replayed.builds
    )
    later = forged(source, replayed, "later", {"builds": builds, "inputs": replayed.inputs.model_copy(update={"model": "another/model"})})
    assert main(["--store", str(source.store.root), "eval", "--against", replayed.id, later.id]) == 0
    printed = capsys.readouterr().out
    assert printed.splitlines()[0] == f"{replayed.id} against {later.id}"
    assert f"  {replayed.id}: 3 of 3 complete" in printed.splitlines()
    assert "inputs that differ: model" in printed
    options = next(line for line in printed.splitlines() if "| options" in line)
    assert options.strip().startswith("moved") and "accept, keep_existing" in options
    assert any(line.strip().startswith("stable") and "| outcome" in line for line in printed.splitlines())


def test_against_refuses_evals_of_another_build_and_names_a_re_recorded_source_run_among_the_inputs(source, replayed, capsys):
    unknown = forged(source, replayed, "no-run", {"inputs": replayed.inputs.model_copy(update={"source": "build-20261101T000000"})})
    assert main(["--store", str(source.store.root), "eval", "--against", replayed.id, unknown.id]) == 2
    assert "holds no run build-20261101T000000" in capsys.readouterr().err
    other = source.run.model_copy(update={"id": "build-20261102T000000", "functions": ("src/requests/models.py::Response.json",)})
    source.store.write_manifest(other)
    elsewhere = forged(source, replayed, "other-build", {"inputs": replayed.inputs.model_copy(update={"source": other.id})})
    assert main(["--store", str(source.store.root), "eval", "--against", replayed.id, elsewhere.id]) == 2
    assert "cannot be set side by side" in capsys.readouterr().err
    again = source.run.model_copy(update={"id": "build-20261103T000000"})
    source.store.write_manifest(again)
    recorded = forged(source, replayed, "re-recorded", {"inputs": replayed.inputs.model_copy(update={"source": again.id})})
    assert main(["--store", str(source.store.root), "eval", "--against", replayed.id, recorded.id]) == 0
    assert "inputs that differ: source" in capsys.readouterr().out


def test_against_an_incomplete_eval_is_partial_names_the_rest_and_reads_only_the_complete_builds(source, replayed, capsys):
    spent = replayed.builds[2].model_copy(update={"state": "spent_out", "detail": "stopped at compose", "journeys": ()})
    builds = (replayed.builds[0], replayed.builds[1], spent)
    incomplete = forged(source, replayed, "spent", {"builds": builds, "comparison": replayed.comparison.model_copy(update={"verdict": "incomplete"})})
    assert main(["--store", str(source.store.root), "eval", "--against", replayed.id, incomplete.id]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed[0] == f"{replayed.id} against {incomplete.id}, partial: each field stands on the complete builds alone and meets no line of the bar"
    assert printed[2] == f"  {incomplete.id}: 2 of 3 complete; build 3 spent out: stopped at compose"
    outcome = next(line for line in printed if "| outcome" in line)
    assert outcome.strip().startswith("stable") and outcome.count("written") == 5


def test_against_refuses_an_eval_with_no_complete_build(source, replayed, capsys):
    missed = tuple(build.model_copy(update={"state": "store_miss", "detail": "no recorded frame reply", "journeys": ()}) for build in replayed.builds)
    empty = forged(source, replayed, "empty", {"builds": missed, "comparison": replayed.comparison.model_copy(update={"verdict": "incomplete"})})
    assert main(["--store", str(source.store.root), "eval", "--against", replayed.id, empty.id]) == 2
    assert "has no complete build" in capsys.readouterr().err
