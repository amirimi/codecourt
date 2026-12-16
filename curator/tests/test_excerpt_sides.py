"""A member the two sides of an excerpt share word for word is shown on both, with the same lines (section 8,
"Distilling"), so the diff marks only what the change wrote."""

import pytest

from curator.domain.distil import FilePlan, changed_line_count, show_on_both_sides
from curator.domain.elision import cut, shared_units
from curator.domain.go_reader import GoReader
from curator.domain.hunks import marker_problem, uneven_members
from curator.domain.python_reader import PythonReader
from curator.domain.source_shape import SourceReader

PYTHON = PythonReader()
GO = GoReader()
LONG_BODY = "".join(f"    step_{index} = value + {index}\n" for index in range(30))
BEFORE = (
    "from .compat import parse\n\n\n"
    "def opened(url):\n    return parse(url)\n\n\n"
    f"def read(value):\n{LONG_BODY}    return value\n\n\n"
    "def dropped(url):\n    return url\n"
)
AFTER = (
    "from .compat import parse\n\n\n"
    "def opened(url):\n    url = url.strip()\n    return parse(url)\n\n\n"
    f"def read(value):\n{LONG_BODY}    return value\n\n\n"
    "def added(url):\n    return url\n"
)
GO_BEFORE = (
    "package p\n\nfunc (c *Conn) Read() error {\n\treturn nil\n}\n\n"
    "func (c *Conn) finish(err error) {\n\tc.mu.Lock()\n\tc.done = true\n\tc.mu.Unlock()\n}\n"
)
GO_AFTER = GO_BEFORE.replace("\treturn nil\n", "\tif c.done {\n\t\treturn errClosed\n\t}\n\treturn nil\n")


def span_of(reader: SourceReader, source: str, name: str) -> tuple[int, int]:
    return next((unit.start, unit.end) for unit in reader.units(source) if unit.name == name)


def balanced(plan: FilePlan, reader: SourceReader = PYTHON, before: str = BEFORE, after: str = AFTER) -> tuple[str, str]:
    show_on_both_sides(plan, reader, before, after)
    return cut(reader, before, plan.before, plan.inside_before).text, cut(reader, after, plan.after, plan.inside_after).text


def test_shared_units_are_those_with_the_same_text_at_both_revisions():
    assert [name for name, _, _ in shared_units(PYTHON, BEFORE, AFTER)] == ["from .compat", "read"]


@pytest.mark.parametrize(("before_names", "after_names"), [({"opened"}, {"opened", "read", "from .compat"}), ({"opened", "read", "from .compat"}, {"opened"})])
def test_a_shared_member_one_side_needs_whole_is_whole_on_both(before_names, after_names):
    plan = FilePlan(path="p.py", after=set(after_names), before=set(before_names), altered={"opened"}, removable=[])
    before, after = balanced(plan)
    assert "def read(value):" in before and "def read(value):" in after and "from .compat import parse" in before
    assert changed_line_count(before, after) == 1


def test_a_shared_member_shows_the_lines_either_side_needs_under_lines_added_above_it():
    before_start, before_end = span_of(PYTHON, BEFORE, "read")
    after_start, after_end = span_of(PYTHON, AFTER, "read")
    plan = FilePlan(
        path="p.py", after={"opened", "read"}, before={"opened", "read"}, altered={"opened"}, removable=[],
        inside_after={"read": frozenset({after_start, after_start + 1, after_end})},
        inside_before={"read": frozenset({before_start, before_start + 15, before_end})},
    )
    before, after = balanced(plan)
    assert after_start == before_start + 1
    assert "step_0 " in before and "step_0 " in after and "step_14 " in before and "step_14 " in after
    assert changed_line_count(before, after) == 1
    assert before.count("lines not shown") == after.count("lines not shown") == 2
    cutting = cut(PYTHON, AFTER, plan.after, plan.inside_after)
    assert marker_problem(PYTHON, AFTER, cutting.kept, cutting.markers) is None


def test_a_gap_too_short_to_mark_is_filled_on_both_sides():
    before_start, before_end = span_of(PYTHON, BEFORE, "read")
    after_start, after_end = span_of(PYTHON, AFTER, "read")
    plan = FilePlan(
        path="p.py", after={"read"}, before={"read"}, altered=set(), removable=[],
        inside_after={"read": frozenset({after_start, *range(after_start + 10, after_end + 1)})},
        inside_before={"read": frozenset({*range(before_start, before_start + 5), before_end})},
    )
    before, after = balanced(plan)
    assert "lines not shown" not in before and "lines not shown" not in after


def test_a_member_whole_on_one_side_and_cut_on_the_other_is_whole_on_both():
    after_start, after_end = span_of(PYTHON, AFTER, "read")
    plan = FilePlan(
        path="p.py", after={"read"}, before={"read"}, altered=set(), removable=[],
        inside_after={"read": frozenset({after_start, after_end})},
    )
    before, after = balanced(plan)
    assert before == after and "lines not shown" not in after


def test_members_the_change_added_or_removed_stay_on_their_own_side():
    plan = FilePlan(path="p.py", after={"added"}, before={"dropped"}, altered={"added"}, removable=[])
    before, after = balanced(plan)
    assert (before, after) == ("def dropped(url):\n    return url\n", "def added(url):\n    return url\n")


def test_a_go_method_that_only_ran_differently_is_shown_on_both_sides():
    plan = FilePlan(path="p.go", after={"Conn.Read", "Conn.finish"}, before={"Conn.Read"}, altered={"Conn.Read"}, removable=[])
    before, after = balanced(plan, GO, GO_BEFORE, GO_AFTER)
    assert "finish(err error)" in before and "finish(err error)" in after
    assert changed_line_count(before, after) == 3


def lines_of(reader: SourceReader, source: str, names: set[str]) -> frozenset[int]:
    return frozenset(line for start, end in cut(reader, source, names).kept for line in range(start, end + 1))


def test_the_gate_names_a_shared_member_the_sides_show_differently():
    whole = lines_of(PYTHON, AFTER, {"opened", "read"})
    assert uneven_members(PYTHON, BEFORE, AFTER, lines_of(PYTHON, BEFORE, {"opened"}), whole) == ("read",)
    assert uneven_members(PYTHON, BEFORE, AFTER, lines_of(PYTHON, BEFORE, {"opened", "read"}), whole) == ()
    assert uneven_members(PYTHON, BEFORE, AFTER, lines_of(PYTHON, BEFORE, {"opened", "read"}), whole - {30}) == ("read",)
    assert uneven_members(PYTHON, BEFORE, AFTER, lines_of(PYTHON, BEFORE, {"dropped"}), lines_of(PYTHON, AFTER, {"added"})) == ()
