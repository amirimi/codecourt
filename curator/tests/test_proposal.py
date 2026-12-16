"""Probe proposal from test files by AST. The reference twelve probes are checked in test_assemble.py."""

from curator.domain.proposal import added_lines, changed_members, changed_tests, proposed_calls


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


TEST_FILE_BEFORE = '''import pytest


def helper():
    return 1


def test_kept():
    assert helper() == 1


def test_changed():
    assert helper() == 1


class TestGroup:
    def test_method(self):
        assert True

    def not_a_test(self):
        return 2


class Helper:
    def test_ignored(self):
        assert True
'''
TEST_FILE_AFTER = TEST_FILE_BEFORE.replace("def test_changed():\n    assert helper() == 1", "def test_changed():\n    assert helper() == 2").replace(
    "    def not_a_test(self):", "    def test_added_method(self):\n        assert False\n\n    def not_a_test(self):"
) + '''

@pytest.mark.parametrize("value", [1, 2])
def test_added(value):
    assert value
'''


def test_changed_tests_lists_added_tests_first_then_changed_ones_as_node_ids():
    found = changed_tests("tests/test_x.py", TEST_FILE_BEFORE, TEST_FILE_AFTER)
    assert [test.node for test in found] == ["tests/test_x.py::TestGroup::test_added_method", "tests/test_x.py::test_added", "tests/test_x.py::test_changed"]
    assert [test.added for test in found] == [True, True, False]
    added = found[1]
    assert TEST_FILE_AFTER.splitlines()[added.start - 1].startswith("@pytest.mark.parametrize")


def test_changed_tests_of_a_new_file_are_all_added():
    found = changed_tests("tests/test_new.py", None, TEST_FILE_BEFORE)
    assert [test.node for test in found] == ["tests/test_new.py::test_kept", "tests/test_new.py::test_changed", "tests/test_new.py::TestGroup::test_method"]


def test_changed_tests_of_a_file_that_does_not_parse_are_none():
    assert changed_tests("tests/test_x.py", None, "def test_(:\n") == ()


def test_changed_tests_reads_classes_whose_name_starts_with_test_in_either_case():
    source = "class test_Channel:\n    def test_close(self):\n        assert True\n\n\nclass Helper:\n    def test_never(self):\n        assert True\n"
    assert [test.node for test in changed_tests("t/unit/test_x.py", None, source)] == ["t/unit/test_x.py::test_Channel::test_close"]
