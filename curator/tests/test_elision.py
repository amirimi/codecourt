"""Elision keeps whole statements and class members, byte-identical, and describes an excerpt by upstream ranges."""

from curator.domain.elision import changed_names, cut, is_elided_from, member_texts
from curator.domain.python_reader import PythonReader


READER = PythonReader()
SOURCE = '''"""A module docstring."""
import os
from .utils import a, b

# a comment that goes with the constant
LIMIT = 3


class Mixin(object):
    """Class docs."""

    def first(self):
        return os.sep

    @staticmethod
    def second(value):
        if value:
            return LIMIT
        return 0


def helper():
    return Mixin().first()
'''


def test_units_name_statements_members_and_class_headers():
    found = {unit.name: unit for unit in READER.units(SOURCE)}
    assert found["<docstring>"].kind == "docstring"
    assert found["from .utils"].start == 3
    assert found["Mixin"].kind == "class_header" and found["Mixin"].end == 9
    assert found["Mixin.second"].start == 15 and found["Mixin.second"].end == 19
    assert found["Mixin.<docstring>"].kind == "member"


def test_a_cut_keeps_whole_members_with_their_header_and_upstream_spacing():
    cutting = cut(READER, SOURCE, {"from .utils", "Mixin.second"})
    assert cutting.text == (
        "from .utils import a, b\n\n\nclass Mixin(object):\n\n"
        "    @staticmethod\n    def second(value):\n        if value:\n            return LIMIT\n        return 0\n"
    )
    assert cutting.names == ("from .utils", "Mixin.second")
    assert is_elided_from(cutting.text, SOURCE)
    lines = SOURCE.splitlines(keepends=True)
    assert "".join("".join(lines[start - 1:end]) for start, end in cutting.kept) == cutting.text


def test_kept_members_are_byte_identical_to_upstream():
    texts = member_texts(READER, SOURCE, ["Mixin.first", "helper", "absent"])
    assert texts["Mixin.first"] == "    def first(self):\n        return os.sep\n"
    assert set(texts) == {"Mixin.first", "helper"}


def test_changed_names_compare_by_name_and_exact_text():
    after = SOURCE.replace("return 0", "return -1").replace("from .utils import a, b", "from .utils import a, b, c")
    altered, removed = changed_names(READER, SOURCE, after)
    assert altered == {"Mixin.second", "from .utils"}
    assert removed == set()
    altered, removed = changed_names(READER, SOURCE, SOURCE.replace("def helper():\n    return Mixin().first()\n", ""))
    assert altered == set() and removed == {"helper"}


def test_an_altered_line_or_a_reordered_member_is_no_longer_elided_from_upstream():
    cutting = cut(READER, SOURCE, {"Mixin.first", "Mixin.second"})
    assert is_elided_from(cutting.text, SOURCE)
    assert not is_elided_from(cutting.text.replace("os.sep", "os.pathsep"), SOURCE)
    first = "    def first(self):\n        return os.sep\n"
    reordered = cutting.text.replace(first, "") + "\n" + first
    assert not is_elided_from(reordered, SOURCE)
