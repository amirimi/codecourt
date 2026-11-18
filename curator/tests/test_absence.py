"""The absence query reads a parametrize table by its names, so a test row that passes the input counts."""

from curator.domain.claims import passes_arguments

TABLE = '''
import pytest

@pytest.mark.parametrize(
    "value, expected",
    (
        ("text/plain; no_equals ", ("text/plain", {"no_equals": True})),
        ("text/html", ("text/html", {})),
    ),
)
def test_parse(value, expected):
    assert _parse_content_type_header(value) == expected
'''

SINGLE = '''
import pytest

@pytest.mark.parametrize("url", ["http://a", "http://b"])
def test_strip(url):
    assert should_strip_auth(url, "https://c")
'''


def test_a_row_whose_named_column_holds_the_input_passes_it_even_with_an_expected_column():
    assert passes_arguments(TABLE, "_parse_content_type_header", [["text/plain; no_equals "]])


def test_an_input_no_row_holds_is_not_passed():
    assert not passes_arguments(TABLE, "_parse_content_type_header", [["text/xml"]])


def test_a_single_name_table_and_a_literal_argument_combine_into_the_call():
    assert passes_arguments(SINGLE, "should_strip_auth", [["http://b", "https://c"]])
    assert not passes_arguments(SINGLE, "should_strip_auth", [["http://b", "https://d"]])
