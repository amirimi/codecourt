"""A behaviour table's cells and flips, and which behaviour changes have a consequence (rulebook 4)."""

from datetime import UTC, datetime

from curator.domain.consequence import Consequence, NoConsequence, consequences
from curator.domain.contracts import Observation
from curator.domain.lineage import FunctionChange, Lineage
from curator.domain.table import Row, Table, cell_of


def observation(outcome: str, value: object = None, exception: str | None = None, repeats: int = 2, detail: str | None = None) -> Observation:
    return Observation.model_validate(
        {"id": "o1", "probe_id": "p1", "revision": "r1", "outcome": outcome, "value": value, "exception": exception, "detail": detail, "lines": [], "used": {}, "harness_sha256": "h", "image": "i", "repeats": repeats, "environment": None}
    )


def test_an_error_a_changed_signature_would_give_is_unobserved_and_any_other_is_a_value():
    assert cell_of(observation("raised", exception="AttributeError"), 2) is None
    assert cell_of(observation("raised", exception="TypeError"), 2) is None
    assert cell_of(observation("raised", exception="ValueError"), 2) == "raises ValueError"


def test_a_test_failing_with_a_type_error_about_its_arguments_is_unobserved_and_one_about_its_data_is_a_failure():
    arguments = observation("failed", exception="TypeError", detail="strip() takes 1 positional argument but 2 were given")
    data = observation("failed", exception="TypeError", detail="a bytes-like object is required, not 'str'")
    assert cell_of(arguments, 2) is None
    assert cell_of(data, 2) == "failed"


def test_a_cell_run_fewer_times_than_the_policy_asks_or_that_the_harness_could_not_run_is_unobserved():
    assert cell_of(observation("value", value=True, repeats=1), 2) is None
    assert cell_of(observation("unharnessable"), 2) is None
    assert cell_of(observation("value", value=True), 2) == "true"
    assert cell_of(observation("absent"), 2) == "absent"


def table(rows: dict[str, list[str | None]], revisions: tuple[str, ...]) -> Table:
    cells = {(row, revision): value for row, values in rows.items() for revision, value in zip(revisions, values, strict=True)}
    parents = dict(zip(revisions[1:], revisions, strict=False))
    return Table(lineage="pkg/mod.py::strip", revisions=revisions, parents=parents, paths={}, rows=tuple(Row(key=row, label=row, introduced_by=revisions[1], tier="harness", args=(), test=None) for row in rows), cells=cells)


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
    between = Table(lineage=found.lineage, revisions=found.revisions, parents={"r1": "r0", "r2": "p2"}, paths={}, rows=found.rows, cells={**found.cells, ("a", "p2"): "false"})
    assert between.flips_at("r1") == ("a",)
    assert between.flips_at("r2") == ()


def test_a_change_whose_rows_flip_again_later_has_that_change_as_its_consequence():
    found = table({"a": ["absent", "true", "false"], "b": ["absent", "true", "true"]}, ("r0", "r1", "r2"))
    results = consequences(found, history(("r1", None), ("r2", None)))
    assert results[0] == Consequence(cut="r1", consequence="r2", kind="flipped", rows=("a",), flipped_at_cut=("a", "b"))
    assert results[1] == NoConsequence(cut="r2", flipped_at_cut=("a",))


def test_a_reverted_change_has_its_revert_as_its_consequence():
    found = table({"a": ["false", "true"]}, ("r0", "r1abcdef"))
    results = consequences(found, history(("r1abcdef", None), ("r9", "r1abcdef")))
    assert results == (Consequence(cut="r1abcdef", consequence="r9", kind="reverted", rows=(), flipped_at_cut=("a",)),)

