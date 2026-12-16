"""Trimming a harness excerpt whose executed members do not fit whole (section 8, "Distilling"): each kept member is
cut to its signature, its changed lines, the lines a run executed and the headers around them, and a member whose cut
would not parse stays whole so the harness can still run it."""

import ast

from curator.domain.distil import runnable_lines
from curator.domain.elision import cut, holds_marker, line_count
from curator.domain.python_reader import PythonReader

READER = PythonReader()


def long_branch(length: int) -> str:
    rest = "".join(f"        step_{index} = value + {index}\n" for index in range(length))
    return (
        "def handle(value, strict):\n"
        "    if strict:\n"
        "        value = value.strip()\n"
        "        return value\n"
        "    else:\n"
        f"{rest}"
        "        return value\n"
    )


def kept(cutting_kept: tuple[tuple[int, int], ...]) -> set[int]:
    return {line for start, end in cutting_kept for line in range(start, end + 1)}


def test_a_member_past_the_line_limit_keeps_its_signature_executed_and_changed_lines_and_marks_the_rest():
    source = long_branch(150)
    executed = frozenset({2, 3, 4})
    inside = runnable_lines(READER, source, {"handle"}, frozenset({3}), executed)
    cutting = cut(READER, source, {"handle"}, inside)
    assert line_count(source) > 120 and line_count(cutting.text) <= 120
    assert holds_marker(cutting.text)
    ast.parse(cutting.text)
    assert {1} | executed <= kept(cutting.kept)


def test_a_member_whose_cut_would_not_parse_stays_whole():
    body = "".join(f"        step_{index} = 1\n" for index in range(20))
    source = "def guarded():\n    try:\n        run()\n    except OSError:\n" + body + "        raise\n"
    assert runnable_lines(READER, source, {"guarded"}, frozenset(), frozenset({2, 3})) == {}
