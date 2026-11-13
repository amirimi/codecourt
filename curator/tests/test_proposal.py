"""Probe proposal from test files by AST. The reference twelve probes are checked in test_assemble.py."""

from curator.domain.proposal import added_lines, changed_members, proposed_calls


BEFORE = '''class Mixin:
    def strip(self, old, new):
        return old != new

    def keep(self):
        return 1


def helper(x):
    return x
'''
AFTER = BEFORE.replace("return old != new", "return old.lower() != new.lower()") + "\n\ndef added(y):\n    return y\n"
TARGETS = {"strip": "pkg/mod.py::Mixin.strip"}
OLD_TESTS = '''import pytest


def test_strip_differs(s):
    assert s.strip('a', 'b')
    assert not s.strip('a', 'a')
    assert s.strip('a', 'b') == True
    assert s.strip(compute(), 'b')
    assert s.strip('a', new='b')
    assert other('a', 'b')
'''
NEW_TESTS = OLD_TESTS + '''

@pytest.mark.parametrize('old, new, expected', (
    ('A', 'a', False),
    ('B', 'c', True),
))
def test_strip_ignores_case(s, old, new, expected):
    assert s.strip(old, new) is expected
'''


def test_changed_members_are_the_functions_whose_code_differs_or_is_new():
    assert changed_members(BEFORE, AFTER) == ("Mixin.strip", "added")
    assert changed_members(None, "def f():\n    pass\n") == ("f",)


def test_rows_the_fix_added_come_first_then_older_literal_asserts_on_the_same_target():
    calls = proposed_calls(NEW_TESTS, TARGETS, added_lines(OLD_TESTS, NEW_TESTS), 16)
    assert [(call.args, call.asserted, call.added) for call in calls] == [
        (("A", "a"), False, True),
        (("B", "c"), True, True),
        (("a", "b"), True, False),
        (("a", "a"), False, False),
    ]
    assert calls[0].target == "pkg/mod.py::Mixin.strip"
    assert (calls[0].start, calls[0].end) == (14, 14)


def test_the_limit_keeps_the_fix_rows():
    calls = proposed_calls(NEW_TESTS, TARGETS, added_lines(OLD_TESTS, NEW_TESTS), 1)
    assert [call.args for call in calls] == [("A", "a")]
