"""The Curator dashboard's figures: every pull request on one line, the steps of a scan as they pass, and a sample file
CodeCourt's own tests draw the dashboard from."""

import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import get_args

import pytest

from curator.adapters.package_data import policy_file
from curator.adapters.store import FileStore, append_line, write_atomically
from curator.commands.figures import write_figures
from curator.commands.scan import live_scan
from curator.commands.wiring import CommandStopped, policy_and_profile
from curator.domain.archive import Scanned
from curator.domain.families import REGISTRY
from curator.domain.policy import load_policy
from curator.domain.scan import Bug, ClosedLine, MappedFix, Outcome, Piece, RejectedOutcome, Scan, ScannedLink, ScannedPull, SpokenPiece
from curator.domain.steps import STEPS, Progress, StepRecord, Tally
from curator.services.figures import closed_samples, figures, limits, merged_lines, merged_samples, read_results
from curator.services.scan import Judged, Settled
from curator.services.steps import StepLog, latest_steps, read_progress

AT = datetime(2027, 1, 1, 12, tzinfo=UTC)


def pull(number: int, outcome: Outcome, reason=None) -> ScannedPull:
    return ScannedPull(number=number, title='A "stranger" wrote this', merged_at=AT, merge_commit=f"m{number}", functions=("a.py::f",), outcome=outcome, reason=reason)


def every_outcome() -> tuple[ScannedPull, ...]:
    settled = [outcome for outcome in get_args(Outcome) if outcome != "unproven"]
    return (*(pull(number, outcome) for number, outcome in enumerate(settled, start=1)), pull(90, "unproven", "no_tests"), pull(91, "unproven", "flaky"))


def finished(store: FileStore, key: str, repository: str) -> None:
    folder = store.root / "scans" / key
    pieces = (
        Piece(later=4, earlier=1, kind="lines", result="broke", functions=("a.py::f",), later_commit="m4", earlier_commit="m1", rows=()),
        SpokenPiece(piece="rejected", pull=200, commit="h", functions=("a.py::f",), comments=()),
    )
    closed = tuple(ClosedLine(number=200 + place, title="No", closed_at=AT, head="h", functions=(), outcome=outcome) for place, outcome in enumerate(get_args(RejectedOutcome)))
    link = ScannedLink(later=4, earlier=1, commit="m1", kind="lines", evidence="", dropped=None, verdict="broke")
    bug = Bug(issue=7, fixes=(MappedFix(pull=90, by="title", evidence="fix", earlier=1, proven=False),))
    for name, records in (("pulls", every_outcome()), ("closed", closed), ("links", (link,)), ("pieces", pieces), ("bugs", (bug,))):
        for record in records:
            append_line(folder / f"{name}.jsonl", record.model_dump_json())
    done = Scanned(repository=repository, head="h", checked_at=AT, pulls=16, pieces=2, changes=3)
    write_atomically(store.root / "archive" / key / "scanned.json", done.model_dump_json().encode())


def running(store: FileStore, key: str) -> None:
    folder = store.root / "scans" / key
    for step, state in (("admit", "done"), ("clone", "done"), ("list", "done"), ("link", "running"), ("prove", "running")):
        append_line(folder / "steps.jsonl", StepRecord(step=step, state=state, at=AT).model_dump_json())
    progress = Progress(settled=30, total=120, stored_runs=44, tallies=(Tally(outcome="piece", reason=None, count=5), Tally(outcome="unproven", reason="no_tests", count=25)))
    write_atomically(folder / "progress.json", progress.model_dump_json().encode())


@pytest.fixture
def store(tmp_path) -> FileStore:
    found = FileStore(tmp_path)
    finished(found, "psf-requests", "psf/requests")
    running(found, "grpc-grpc-go")
    return found


def results(store: FileStore, key: str):
    return read_results("owner/name", store.root / "scans" / key, store.root / "archive" / key)


def test_every_pull_request_read_is_on_exactly_one_line(store):
    found = results(store, "psf-requests")
    assert sum(sample.value for sample in (*merged_samples(found), *closed_samples(found))) == len(found.pulls) + len(found.closed)


def test_a_line_exists_for_every_way_a_merged_pull_request_can_end():
    assert len(merged_lines()) == len(set(merged_lines())) == 19
    assert merged_lines()[0].startswith("Kept") and merged_lines()[1].startswith("Kept")


def test_a_running_scan_shows_its_progress_and_what_it_settled_so_far(store):
    found = results(store, "grpc-grpc-go")
    counted = Counter({dict(sample.labels)["line"]: sample.value for sample in merged_samples(found) if sample.value})
    assert counted == {"Kept: a test proves it": 5, "Dropped: no test": 25}
    assert 'curator_progress{repository="owner/name",count="settled"} 30' in figures((found,), 40)
    for unknown in ("curator_limit{", "curator_unmerged{", "curator_pieces{", "curator_substep{"):
        assert unknown not in figures((found,), 40)


def test_a_scan_from_before_steps_were_recorded_takes_them_from_its_results(store):
    found = results(store, "psf-requests")
    assert [found.steps[step] for step in STEPS] == ["done"] * 7 + ["not_needed"]


def test_a_limit_carries_the_figure_it_is_held_against(store):
    assert [limit.value for limit in limits(results(store, "psf-requests"), 40)] == [1, 100, 0, 100, 100]


def test_the_dashboard_colours_each_limit_at_the_bound_its_name_states(store, codecourt):
    board = json.loads((codecourt.root / "deploy/grafana/system/dashboards/curator.json").read_text())
    (panel,) = (panel for panel in board["panels"] if panel["title"] == "Limits")
    coloured = {rule["matcher"]["options"] for rule in panel["fieldConfig"]["overrides"]}
    enough = load_policy(policy_file(), REGISTRY).scan.enough
    assert {limit.name for limit in limits(results(store, "psf-requests"), enough)} <= coloured


def test_nothing_a_stranger_wrote_reaches_the_figures(store):
    assert "stranger" not in write_figures(store).read_text()


def test_the_sample_the_dashboard_is_tested_on_is_what_the_curator_writes(store, codecourt):
    sample = (codecourt.root / "tests" / "data" / "curator.prom").read_text()
    assert sample.startswith(write_figures(store).read_text())


def test_the_figures_go_to_the_configured_folder(store, monkeypatch, tmp_path):
    monkeypatch.setenv("CURATOR_FIGURES", str(tmp_path / "elsewhere"))
    assert write_figures(store) == tmp_path / "elsewhere" / "curator.prom"


@pytest.fixture
def log(tmp_path) -> StepLog:
    clock = iter(AT + timedelta(seconds=10 * tick) for tick in range(1000))
    return StepLog(folder=tmp_path, now=lambda: next(clock), stored_runs=lambda: 3, changed=lambda: None)


def states(folder: Path) -> dict:
    return {step: record.state for step, record in latest_steps(folder).items()}


def settled(number: int, total: int) -> Settled:
    return Settled(judged=Judged(pull=pull(number, "first_edit")), number=number, total=total)


def test_the_first_settled_pull_request_ends_the_listing(log, tmp_path):
    with log.step("list", (CommandStopped,)):
        assert states(tmp_path) == {"list": "running"}
        log.report(settled(1, 2))
        assert states(tmp_path) == {"list": "done", "link": "running", "prove": "running"}
        log.report(settled(2, 2))
    assert states(tmp_path) == {"list": "done", "link": "done", "prove": "done"}
    assert read_progress(tmp_path) == Progress(settled=2, total=2, stored_runs=3, tallies=(Tally(outcome="first_edit", reason=None, count=2),))


@pytest.mark.parametrize(("error", "state"), [(CommandStopped("wait"), "stopped"), (RuntimeError("bug"), "failed")])
def test_an_error_leaves_every_running_step_stopped_or_failed(log, tmp_path, error, state):
    with pytest.raises(type(error)), log.step("list", (CommandStopped,)):
        log.report(settled(1, 9))
        raise error
    assert states(tmp_path) == {"list": "done", "link": state, "prove": state}



def test_a_live_scan_records_every_step_it_passes_and_leaves_the_dashboard_s_figures(tmp_path, monkeypatch):
    policy, profile = policy_and_profile("psf-requests")
    store = FileStore(tmp_path)
    found = Scan(repository=profile.repository, since=policy.scan.since, head="h", pulls=(pull(1, "first_edit"),), closed=(), links=(), pieces=(), bugs=())

    def scanned(store, http, token, git, policy, profile, since, prover, report) -> Scan:
        report(settled(1, 1))
        return found

    monkeypatch.setattr("curator.commands.scan.fetched_git", lambda store, source: None)
    monkeypatch.setattr("curator.commands.scan.github_token", lambda: "token")
    monkeypatch.setattr("curator.commands.scan.scanned", scanned)
    assert live_scan(store, policy, profile, "run") == found
    assert states(tmp_path / "scans" / "psf-requests") == {**dict.fromkeys(("admit", "clone", "list", "link", "prove"), "done"), **dict.fromkeys(("archive", "check", "delete"), "waiting")}
    assert 'curator_merged{repository="psf/requests",order="05",line="Dropped: no earlier change"} 1' in (tmp_path / "figures" / "curator.prom").read_text()
