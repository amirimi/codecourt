"""Hunks inside a member (section 8): a tests journey shows a kept function's signature, its changed lines with
three lines of context, the lines E7 names and the headers of the blocks around them, and marks each longer run."""

from curator.domain.code_shape import in_order_with_markers
from curator.domain.elision import by_name, cut
from curator.domain.hunks import marker_problem, member_lines
from curator.domain.python_reader import PythonReader

READER = PythonReader()


def long_function(changed_at: int) -> str:
    body = []
    for index in range(1, 61):
        if index == changed_at:
            body.append("            value = compute(item, strict=True)\n")
        else:
            body.append(f"            step_{index} = item + {index}\n")
    return (
        "import os\n"
        "\n"
        "\n"
        "@decorated\n"
        "def handle(items,\n"
        "           strict=False):\n"
        "    total = 0\n"
        "    for item in items:\n"
        "        if item:\n"
        + "".join(body)
        + "    return total\n"
    )


def changed_line(source: str) -> int:
    return next(number for number, line in enumerate(source.splitlines(), start=1) if "compute" in line)


def test_a_long_function_with_one_hunk_keeps_signature_headers_context_and_marks_the_rest():
    source = long_function(30)
    handle = by_name(READER.units(source))["handle"]
    line = changed_line(source)
    shown = member_lines(READER, source, handle, frozenset({line}), frozenset())
    assert {4, 5, 6} <= shown
    assert {8, 9} <= shown
    assert set(range(line - 3, line + 4)) <= shown
    cutting = cut(READER, source, {"handle"}, {"handle": shown})
    text = cutting.text
    assert "def handle(items,\n" in text and "    for item in items:\n" in text and "        if item:\n" in text
    assert "            value = compute(item, strict=True)\n" in text
    assert "# [" in text
    marker_lines = [entry for entry in text.splitlines() if "lines not shown" in entry]
    assert all(entry.startswith("            # [") for entry in marker_lines[:-1])
    assert in_order_with_markers(READER, text, source) is None
    assert marker_problem(READER, source, cutting.kept, cutting.markers) is None


def test_a_run_shorter_than_eight_lines_stays_shown():
    source = long_function(6)
    handle = by_name(READER.units(source))["handle"]
    line = changed_line(source)
    shown = member_lines(READER, source, handle, frozenset({line}), frozenset())
    assert set(range(7, line + 4)) <= shown


def test_a_marker_count_that_disagrees_with_upstream_fails():
    source = long_function(30)
    handle = by_name(READER.units(source))["handle"]
    cutting = cut(READER, source, {"handle"}, {"handle": member_lines(READER, source, handle, frozenset({changed_line(source)}), frozenset())})
    first = next(entry for entry in cutting.text.splitlines() if "lines not shown" in entry)
    count = int(first.split("[")[1].split()[0])
    altered = cutting.text.replace(first, first.replace(f"[{count} ", f"[{count + 1} "), 1)
    assert in_order_with_markers(READER, altered, source) is not None


def test_a_marker_over_the_signature_or_an_enclosing_header_is_refused():
    source = long_function(30)
    handle = by_name(READER.units(source))["handle"]
    line = changed_line(source)
    kept = ((handle.start, handle.start), (line, line), (handle.end, handle.end))
    markers = ((handle.start + 1, line - 1), (line + 1, handle.end - 1))
    assert marker_problem(READER, source, kept, markers) is not None


def test_a_statement_that_is_no_function_is_kept_whole():
    source = "TABLE = {\n" + "".join(f"    'k{index}': {index},\n" for index in range(40)) + "}\n"
    table = by_name(READER.units(source))["TABLE"]
    shown = member_lines(READER, source, table, frozenset({20}), frozenset())
    assert shown == frozenset(table.lines())
