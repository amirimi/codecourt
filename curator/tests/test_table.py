"""A behaviour table's cells and flips, and which behaviour changes have a consequence (rulebook 4)."""

from dataclasses import replace
from datetime import UTC, datetime

from curator.domain.consequence import Consequence, Held, Link, NoConsequence, trajectories
from curator.domain.contracts import Observation
from curator.domain.lineage import FunctionChange, Lineage
from curator.domain.budget import BudgetExhausted
from curator.domain.table import Row, Table, absent_before, barren, cell_of, lacks_interface
from curator.services.table import observed_while_budget_lasts

NO_PACKAGES: frozenset[str] = frozenset()


def observation(outcome: str, value: object = None, exception: str | None = None, repeats: int = 2, detail: str | None = None) -> Observation:
    return Observation.model_validate(
        {"id": "o1", "probe_id": "p1", "revision": "r1", "outcome": outcome, "value": value, "exception": exception, "detail": detail, "lines": [], "used": {}, "harness_sha256": "h", "image": "i", "repeats": repeats, "environment": None}
    )


def test_an_error_a_changed_signature_would_give_is_unobserved_and_any_other_is_a_value():
    assert cell_of(observation("raised", exception="AttributeError"), 2, NO_PACKAGES) is None
    assert cell_of(observation("raised", exception="TypeError"), 2, NO_PACKAGES) is None
    assert cell_of(observation("raised", exception="ValueError"), 2, NO_PACKAGES) == "raises ValueError"


def test_a_test_failing_with_a_type_error_about_its_arguments_is_unobserved_and_one_about_its_data_is_a_failure():
    arguments = observation("failed", exception="TypeError", detail="strip() takes 1 positional argument but 2 were given")
    data = observation("failed", exception="TypeError", detail="a bytes-like object is required, not 'str'")
    assert cell_of(arguments, 2, NO_PACKAGES) is None
    assert cell_of(data, 2, NO_PACKAGES) == "failed TypeError: a bytes-like object is required, not 'str'"
    assert cell_of(observation("failed", exception="Failed", detail="DID NOT RAISE <class 'SystemError'>"), 2, NO_PACKAGES) == "failed Failed: DID NOT RAISE <class 'SystemError'>"


def test_a_test_that_fails_for_a_new_reason_has_a_new_value():
    before = cell_of(observation("failed", exception="AssertionError", detail="assert True is False"), 2, NO_PACKAGES)
    after = cell_of(observation("failed", exception="AssertionError", detail="assert False is True"), 2, NO_PACKAGES)
    assert before != after
    assert cell_of(observation("failed"), 2, NO_PACKAGES) == "failed"


def test_a_test_lacks_the_interface_only_when_every_run_failed_on_a_missing_name_or_argument():
    missing = observation("failed", exception="TypeError", detail="ensure() got an unexpected keyword argument 'retry_errors'")
    assert lacks_interface(missing, 2)
    assert not lacks_interface(observation("failed", exception="AttributeError", repeats=1), 2)
    assert not lacks_interface(observation("raised", exception="AttributeError"), 2)
    assert not lacks_interface(observation("failed", exception="AssertionError"), 2)


def test_a_row_is_absent_before_the_change_that_brought_the_interface_its_test_calls():
    cells = {("a", "r0"): None, ("a", "r1"): "passed", ("b", "r0"): None, ("b", "r1"): None, ("c", "r0"): "passed", ("c", "r1"): None}
    lacking = frozenset({("a", "r0"), ("b", "r0"), ("b", "r1"), ("c", "r1")})
    assert absent_before(("r0", "r1"), {"r1": "r0"}, cells, lacking) == {("a", "r0"): "absent"}


def test_a_test_that_only_lost_its_interface_for_a_while_is_never_absent():
    cells = {("a", "r0"): "passed", ("a", "r1"): None, ("a", "r2"): "passed"}
    assert absent_before(("r0", "r1", "r2"), {"r1": "r0", "r2": "r1"}, cells, frozenset({("a", "r1")})) == {}


def test_a_cell_run_fewer_times_than_the_policy_asks_or_that_the_harness_could_not_run_is_unobserved():
    assert cell_of(observation("value", value=True, repeats=1), 2, NO_PACKAGES) is None
    assert cell_of(observation("unharnessable"), 2, NO_PACKAGES) is None
    assert cell_of(observation("value", value=True), 2, NO_PACKAGES) == "true"
    assert cell_of(observation("absent"), 2, NO_PACKAGES) == "absent"


def table(rows: dict[str, list[str | None]], revisions: tuple[str, ...], introduced: dict[str, str] | None = None) -> Table:
    """A table whose every revision's parent is the revision before it. Each row is introduced by `introduced[row]`,
    or by the second revision when the map leaves it out."""
    cells = {(row, revision): value for row, values in rows.items() for revision, value in zip(revisions, values, strict=True)}
    parents = dict(zip(revisions[1:], revisions, strict=False))
    owners = introduced or {}
    found = tuple(Row(key=row, label=row, introduced_by=owners.get(row, revisions[1]), tier="harness", args=(), test=None) for row in rows)
    return Table(lineage="pkg/mod.py::strip", revisions=revisions, parents=parents, paths={}, tested=revisions[1:], rows=found, cells=cells)


def history(*changes: tuple[str, str | None]) -> Lineage:
    found = tuple(
        FunctionChange(sha=sha, path="pkg/mod.py", kind="changed", committed_at=datetime(2020, 1, 1, tzinfo=UTC), subject=sha, tested=True, assertion_changed=False, reverts=reverts, is_revert=reverts is not None)
        for sha, reverts in changes
    )
    return Lineage(path="pkg/mod.py", member="strip", changes=found)


def test_a_flip_needs_an_observed_value_on_both_sides():
    found = table({"a": ["absent", "true", None, "false"]}, ("r0", "r1", "r2", "r3"))
    assert found.flips_at("r1") == ("a",)
    assert found.flips_at("r2") == ()
    assert found.flips_at("r3") == ()


def test_a_flip_compares_a_revision_with_its_parent_so_commits_between_two_columns_are_not_counted():
    found = table({"a": ["false", "true", "false"]}, ("r0", "r1", "r2"))
    between = Table(lineage=found.lineage, revisions=found.revisions, parents={"r1": "r0", "r2": "p2"}, paths={}, tested=found.tested, rows=found.rows, cells={**found.cells, ("a", "p2"): "false"})
    assert between.flips_at("r1") == ("a",)
    assert between.flips_at("r2") == ()


HISTORY = history(("r1", None), ("r2", None), ("r3", None))


def test_a_later_change_whose_own_test_row_flips_on_the_behaviour_the_change_began_fixes_it():
    found = table({"own": ["failed Failed", "failed IndexError", "passed"]}, ("r0", "r1", "r2"), {"own": "r2"})
    first = trajectories(found, history(("r1", None), ("r2", None)), 4, None)[0]
    assert first == Consequence(cut="r1", consequence="r2", kind="fixed", rows=("own",), flipped_at_cut=("own",), chain=(Link(sha="r2", trajectory="fixed"),), end="held", ended_by=None)


def test_a_later_flip_of_a_row_the_later_change_did_not_bring_changes_it_again():
    found = table({"a": ["false", "true", "false"]}, ("r0", "r1", "r2"), {"a": "r1"})
    assert trajectories(found, history(("r1", None), ("r2", None)), 4, None)[0] == NoConsequence(cut="r1", trajectory="changed_again", flipped_at_cut=("a",))


def test_in_a_pair_the_later_change_fixes_the_earlier_whichever_change_brought_the_row():
    found = table({"a": ["false", "true", "false"]}, ("r0", "r1", "r2"), {"a": "r1"})
    first = trajectories(found, history(("r1", None), ("r2", None)), 4, ("r1", "r2"))[0]
    assert first == Consequence(cut="r1", consequence="r2", kind="fixed", rows=("a",), flipped_at_cut=("a",), chain=(Link(sha="r2", trajectory="fixed"),), end="held", ended_by=None)


def test_in_a_pair_a_revert_still_reads_reverted():
    found = table({"a": ["false", "true", "false"]}, ("r0", "r1aaaaaa", "r2bbbbbb"), {"a": "r1aaaaaa"})
    first = trajectories(found, history(("r1aaaaaa", None), ("r2bbbbbb", "r1aaaaaa")), 4, ("r1aaaaaa", "r2bbbbbb"))[0]
    assert isinstance(first, Consequence) and (first.kind, first.consequence) == ("reverted", "r2bbbbbb")


def test_a_refactor_that_touched_one_row_earlier_never_hides_a_fix_that_touched_another_later():
    found = table(
        {"mine": ["false", "true", "false", "false"], "theirs": ["failed Failed", "failed IndexError", "failed IndexError", "passed"]},
        ("r0", "r1", "r2", "r3"),
        {"mine": "r1", "theirs": "r3"},
    )
    first = trajectories(found, HISTORY, 4, None)[0]
    assert isinstance(first, Consequence) and (first.kind, first.consequence, first.rows) == ("fixed", "r3", ("theirs",))


def test_an_untouched_change_holds_when_its_rows_keep_their_value_and_is_unknown_when_one_goes_unobserved():
    held = table({"a": ["false", "true", "true"]}, ("r0", "r1", "r2"), {"a": "r1"})
    assert trajectories(held, history(("r1", None), ("r2", None)), 4, None)[0] == Held(cut="r1", flipped_at_cut=("a",))
    unseen = table({"a": ["false", "true", None]}, ("r0", "r1", "r2"), {"a": "r1"})
    assert trajectories(unseen, history(("r1", None), ("r2", None)), 4, None)[0] == NoConsequence(cut="r1", trajectory="unknown", flipped_at_cut=("a",))


def test_a_reverted_change_has_its_revert_as_its_consequence_and_a_revert_reverted_in_turn_is_followed_to_today():
    found = table({"a": ["false", "true", "false", "true", "true"]}, ("r0", "r1aaaaaa", "r2bbbbbb", "r3cccccc", "r4"), {"a": "r1aaaaaa"})
    lineage = history(("r1aaaaaa", None), ("r2bbbbbb", "r1aaaaaa"), ("r3cccccc", "r2bbbbbb"), ("r4", None))
    first = trajectories(found, lineage, 4, None)[0]
    assert isinstance(first, Consequence)
    assert (first.kind, first.consequence) == ("reverted", "r2bbbbbb")
    assert first.chain == (Link(sha="r2bbbbbb", trajectory="reverted"), Link(sha="r3cccccc", trajectory="reverted"))
    assert first.end == "held"


def test_a_chain_longer_than_the_policy_allows_ends_unknown():
    found = table({"a": ["false", "true", "false", "true", "true"]}, ("r0", "r1aaaaaa", "r2bbbbbb", "r3cccccc", "r4"), {"a": "r1aaaaaa"})
    lineage = history(("r1aaaaaa", None), ("r2bbbbbb", "r1aaaaaa"), ("r3cccccc", "r2bbbbbb"), ("r4", None))
    first = trajectories(found, lineage, 1, None)[0]
    assert isinstance(first, Consequence) and first.chain == (Link(sha="r2bbbbbb", trajectory="reverted"),) and first.end == "unknown"


def test_a_chain_whose_fix_was_later_altered_without_a_fix_ends_changed_again_and_names_that_change():
    found = table({"own": ["failed Failed", "failed IndexError", "passed", "failed KeyError"]}, ("r0", "r1", "r2", "r3"), {"own": "r2"})
    first = trajectories(found, HISTORY, 4, None)[0]
    assert isinstance(first, Consequence)
    assert (first.consequence, first.end, first.ended_by) == ("r2", "changed_again", "r3")


def test_a_table_with_no_behaviour_change_names_the_first_reason_it_gave_none():
    flipping = table({"a": ["false", "true"]}, ("r0", "r1"))
    assert barren(flipping) is None
    assert barren(replace(flipping, tested=())) == "no_tested_change"
    assert barren(replace(flipping, rows=(), cells={})) == "no_test_inputs"
    assert barren(table({"a": [None, None]}, ("r0", "r1"))) == "unobserved"
    assert barren(table({"a": ["true", "true"]}, ("r0", "r1"))) == "no_flip"


def test_test_runs_stop_at_the_change_that_spends_their_budget_and_leave_the_rest_unobserved():
    changes = tuple(FunctionChange(sha=sha, path="pkg/mod.py", kind="changed", committed_at=datetime(2020, 1, 1, tzinfo=UTC), subject=sha, tested=True, assertion_changed=False, reverts=None, is_revert=False) for sha in ("a", "b", "c"))
    ran: list[str] = []

    def observe(change: FunctionChange) -> None:
        ran.append(change.sha)
        if change.sha == "b":
            raise BudgetExhausted("the episode reached 1200 seconds of test runs")

    left = observed_while_budget_lasts(changes, observe)
    assert ran == ["a", "b"]
    assert [change.sha for change in left] == ["b", "c"]


def test_an_import_the_revision_s_own_tree_cannot_satisfy_is_a_failure():
    own = "cannot import name 'create_blocking_portal' from 'anyio' (/work/tree/src/anyio/__init__.py)"
    assert cell_of(observation("errored", exception="ImportError", detail=own), 2, NO_PACKAGES) == "failed ImportError"
    assert cell_of(observation("failed", exception="ImportError", detail=own), 2, NO_PACKAGES) == "failed ImportError"


def test_an_import_the_environment_cannot_satisfy_stays_unobserved():
    environment = "cannot import name 'HTTPScope' from 'hypercorn.typing' (/env/lib/python3.12/site-packages/hypercorn/typing.py)"
    assert cell_of(observation("errored", exception="ImportError", detail=environment), 2, NO_PACKAGES) is None
    assert cell_of(observation("errored", exception="ModuleNotFoundError", detail="No module named 'trustme'"), 2, NO_PACKAGES) is None


def test_an_import_failure_flips_to_a_pass_where_the_change_adds_the_name():
    table = Table(
        lineage="l",
        revisions=("c",),
        parents={"c": "p"},
        paths={"c": "src/anyio/_core.py"},
        tested=("c",),
        rows=(Row(key="t", label="t", introduced_by="c", tier="tests", args=(), test=None),),
        cells={("t", "p"): "failed ImportError", ("t", "c"): "passed"},
    )
    assert table.flips_at("c") == ("t",)


def test_a_missing_module_of_the_project_s_own_package_is_a_failure_and_any_other_stays_unobserved():
    own = frozenset({"marshmallow"})
    assert cell_of(observation("errored", exception="ModuleNotFoundError", detail="No module named 'marshmallow.experimental'"), 2, own) == "failed ModuleNotFoundError"
    assert cell_of(observation("errored", exception="ModuleNotFoundError", detail="No module named 'trustme'"), 2, own) is None
