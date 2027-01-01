from __future__ import annotations

import pytest

from curator.domain.test_imports import held_imports, own_attributes


FILE = '''"""Tests."""
from __future__ import annotations
import math
from math import nothing_here, floor
import no_such_package

SHAPE = nothing_here

def helper():
    return no_such_package.value

def test_plain():
    assert floor(1.5) == 1

def test_missing():
    assert nothing_here(1)

def test_through_a_helper():
    assert helper()

def test_through_a_constant():
    assert SHAPE

class TestGroup:
    def setup_method(self):
        self.floor = floor

    def test_method(self):
        assert self.floor(2.5) == 2

    def test_missing_method(self):
        assert nothing_here
'''


def loaded(text: str) -> dict[str, object]:
    names: dict[str, object] = {}
    exec(compile(held_imports(text), "test_file.py", "exec"), names)
    return names


def run(name: str) -> None:
    exec(f"{name}()", loaded(FILE))


def test_a_test_that_needs_no_missing_name_runs():
    run("test_plain")
    exec("group = TestGroup(); group.setup_method(); group.test_method()", loaded(FILE))


@pytest.mark.parametrize("name", ["test_missing", "test_through_a_helper", "test_through_a_constant", "TestGroup().test_missing_method"])
def test_a_test_that_reaches_a_missing_name_raises_its_import_error(name: str):
    with pytest.raises(ImportError, match="nothing_here|no_such_package"):
        run(name)


def test_a_file_with_every_name_present_reads_the_same():
    exec("test_it()", loaded("from math import floor\n\ndef test_it():\n    assert floor(1.5) == 1\n"))


def test_the_attributes_a_test_class_sets_are_its_own():
    text = "class Late(ValueError):\n    kind = 1\n    def __init__(self):\n        self.text = 'x'\n    def shown(self): ...\n"
    assert own_attributes(text) == {"Late.kind", "Late.text", "Late.__init__", "Late.shown"}


LOADS = '''
import pytest
from math import nothing_here, floor
from math import nothing_else as OTHER

EMPTY = nothing_here.EMPTY
TOTAL = OTHER + 1

@pytest.mark.parametrize("value", [nothing_here(1), 2])
def test_with_missing_values(value):
    assert value

class TestBuilt(nothing_here):
    def test_method(self):
        assert self.value

class TestShaped:
    shape = nothing_here[0]

    def test_shape(self):
        assert self.shape

def test_through_a_value_built_at_load():
    assert EMPTY == TOTAL

def test_plain():
    assert floor(1.5) == 1
'''


def test_a_name_missing_while_the_file_loads_stops_only_the_tests_that_need_it():
    exec("test_plain()", loaded(LOADS))


@pytest.mark.parametrize("name", ["test_with_missing_values()", "TestBuilt().test_method()", "TestShaped().test_shape()", "test_through_a_value_built_at_load()"])
def test_a_test_built_from_a_missing_name_raises_its_import_error(name: str):
    with pytest.raises(ImportError, match="nothing_here|nothing_else"):
        exec(name, loaded(LOADS))
