"""What a fix's own tests prove about an earlier change, from how each one ran at four revisions."""

import pytest

from curator.domain.contracts import Observation
from curator.domain.proof import Cells, State, decides, decides_revert, fix_unshown, obstacle, proved, state_of, verdict

PACKAGES = frozenset({"pkg"})


def observation(outcome: str, exception: str | None = None, detail: str | None = None, repeats: int = 2) -> Observation:
    return Observation.model_validate(
        {"id": "o", "probe_id": "p", "revision": "r", "outcome": outcome, "value": None, "exception": exception, "detail": detail, "lines": [], "used": {}, "harness_sha256": "h", "image": "i", "repeats": repeats, "environment": None}
    )


@pytest.mark.parametrize(
    ("found", "expected"),
    [
        (observation("passed"), "pass"),
        (observation("failed", "AssertionError", "assert 1 == 2"), "fail"),
        (observation("failed", "ValueError", "bad port"), "fail"),
        (observation("failed", "TypeError", "unsupported operand type(s) for +"), "fail"),
        (observation("failed", "TypeError", "f() got an unexpected keyword argument 'x'"), "absent"),
        (observation("failed", "AttributeError", "module 'pkg' has no attribute 'new'"), "absent"),
        (observation("failed", "AttributeError", "'NoneType' object has no attribute 'close'"), "fail"),
        (observation("failed", "AttributeError", "'int' object has no attribute 'lower'"), "fail"),
        (observation("failed", "AttributeError", "'Late' object has no attribute 'text'"), "fail"),
        (observation("failed", "AttributeError", "'Late' object has no attribute 'span'"), "absent"),
        (observation("failed", "AttributeError", "'Marker' object has no attribute 'text'"), "absent"),
        (observation("errored", "ImportError", "cannot import name 'new' from 'pkg.mod' (/work/tree/pkg/mod.py)"), "absent"),
        (observation("errored", "ModuleNotFoundError", "No module named 'boto3'"), "unknown"),
        (observation("errored", "build"), "absent"),
        (observation("errored", "AttributeError", "module 'pkg.tags' has no attribute '_reader'"), "absent"),
        (observation("errored", "AttributeError", "<module 'pkg.tags' from '/work/tree/pkg/tags.py'> has no attribute '_libc'"), "absent"),
        (observation("errored", "AttributeError", "module 'other' has no attribute 'x'"), "unknown"),
        (observation("timeout"), "unknown"),
        (observation("harness_error", repeats=0), "unknown"),
        (observation("passed", repeats=1), "unstable"),
        (observation("failed", "AssertionError", repeats=1), "unstable"),
    ],
)
def test_a_test_run_reads_as_one_state(found, expected):
    assert state_of(found, 2, PACKAGES, frozenset({"Late.text"})) == expected


@pytest.mark.parametrize(
    ("found", "expected"),
    [
        (observation("errored", "Skipped", "Test only on Windows"), "skipped"),
        (observation("timeout"), "time"),
        (observation("harness_error", detail="the environment did not resolve: no solution"), "environment"),
        (observation("harness_error", detail="the runner gave no valid report"), "crash"),
        (observation("errored", "FixtureLookupError", "('httpbin', <SubRequest>)"), "environment"),
    ],
)
def test_what_kept_a_test_from_running_is_named(found, expected):
    assert obstacle(found) == expected


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        ("pass", "fail", "broke"),
        ("fail", "fail", "incomplete"),
        ("absent", "fail", "incomplete"),
        ("pass", "pass", "not_the_cause"),
        ("fail", "pass", "not_the_cause"),
        ("absent", "absent", "not_the_cause"),
        ("unknown", "fail", "unproven"),
        ("unstable", "fail", "unproven"),
        ("pass", "unknown", "unproven"),
    ],
)
def test_an_earlier_change_is_judged_by_a_test_that_fails_before_the_fix_and_passes_after(before: State, after: State, expected):
    assert verdict(before, after) == expected


def test_a_test_decides_only_when_it_fails_before_the_fix_and_passes_after():
    assert decides("fail", "pass")
    assert not decides("absent", "pass")
    assert not decides("pass", "pass")
    assert not decides("fail", "fail")


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ((), "no_tests"),
        ((("absent", "pass"), ("pass", "pass")), "new_interface"),
        ((("pass", "pass"),), "passes_before_the_fix"),
        ((("fail", "fail"),), "fails_after_the_fix"),
        ((("unknown", "unknown"), ("pass", "pass")), "cannot_run"),
        ((("unstable", "pass"),), "flaky"),
        ((("fail", "pass"), ("absent", "pass")), None),
    ],
)
def test_a_fix_its_tests_do_not_show_says_why(rows, expected):
    assert fix_unshown(rows) == expected


def test_a_revert_is_shown_by_the_earlier_change_s_test_passing_only_while_the_change_stood():
    assert decides_revert(Cells(before="absent", after="pass", parent="pass", fixed="absent"))
    assert decides_revert(Cells(before="fail", after="pass", parent="pass", fixed="fail"))
    assert not decides_revert(Cells(before="pass", after="pass", parent="pass", fixed="pass"))
    assert not decides_revert(Cells(before="fail", after="pass", parent="fail", fixed="fail"))
    assert not decides_revert(Cells(before="unknown", after="pass", parent="pass", fixed="fail"))


def test_the_strongest_row_speaks_for_the_pair():
    assert proved(("not_the_cause", "incomplete", "broke")) == "broke"
    assert proved(("not_the_cause", "incomplete")) == "incomplete"
    assert proved(("unproven", "not_the_cause")) == "unproven"
    assert proved(("not_the_cause",)) == "not_the_cause"
