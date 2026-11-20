import pytest

from app.case_contract import plain
from app.case_sources import quote_problem


RELEASE_NOTES = """2.32.0 (2024-05-20)
-------------------

**Improvements**

- `verify=True` now reuses a global SSLContext which should improve
  request time variance between first and subsequent requests. It should
  also minimize certificate load time on Windows systems when using a Python
  version built with OpenSSL 3.x. (#6667)
- See [the advisory](https://github.com/psf/requests/security/advisories/GHSA-9wx4-h78v-vm56) for details.
"""


def test_plain_text_drops_markdown_links_and_collapses_whitespace():
    assert plain("See [the advisory](https://example.com/a)  for\n  details.") == "See the advisory for details."


def test_plain_text_reads_restructured_text_code_as_markdown_code():
    assert plain("- Fixed ``EventSourceResponse.wait()`` swallowing user cancellation.") == (
        "- Fixed `EventSourceResponse.wait()` swallowing user cancellation."
    )


def test_a_quote_is_found_across_the_line_breaks_of_its_source():
    quote = "`verify=True` now reuses a global SSLContext which should improve request time variance between first and subsequent requests."
    assert quote_problem(quote, RELEASE_NOTES) is None


def test_a_quote_is_found_where_its_source_links_the_words():
    assert quote_problem("See the advisory for details.", RELEASE_NOTES) is None


def test_words_the_source_does_not_hold_are_refused():
    assert quote_problem("`verify=True` now reuses a global SSLContext everywhere.", RELEASE_NOTES) == "not_in_source"


def test_a_quote_of_three_sentences_is_refused():
    assert quote_problem("One. Two. Three.", "One. Two. Three.") == "too_many_sentences"


@pytest.mark.parametrize("quote", ["It took 0.68 s in total.", "Use e.g.x here. Then stop."])
def test_a_decimal_or_a_dot_inside_a_word_ends_no_sentence(quote):
    assert quote_problem(quote, quote) is None


def test_a_quote_past_320_characters_is_refused():
    quote = "a" * 321
    assert quote_problem(quote, quote) == "too_long"
