"""The word runs T3 compares: content words only, so a single letter such as the `f` of "f-string" never joins a run."""

from curator.domain.evidence_text import quote_fits
from curator.domain.prose_check import content_words, states_absence, word_pairs


def test_single_letters_and_stop_words_are_not_content_words():
    assert content_words("Use an f-string for the messages") == ("use", "string", "message")


def test_a_run_never_starts_at_a_single_letter():
    assert ("f", "string") not in word_pairs("format it with an f string")


def test_none_as_a_choice_of_value_is_not_an_absence_and_none_of_is():
    assert not states_absence("On the same scheme, the default port or none keeps the header.")
    assert states_absence("None of the tests passed that input.")


def test_a_quote_fits_by_codecourt_s_own_sentence_count_which_ends_a_sentence_at_every_full_stop_before_a_space(limits):
    limit = limits.limit("quote")
    assert limit is not None
    abbreviated = "A consumer that needs the first tag (e.g. next(iter(...))) can stop early. I think this is nicer."
    assert not quote_fits(abbreviated, limit, limits)
    assert quote_fits("I think this is slightly nicer, and it ties in nicely.", limit, limits)
    assert not quote_fits("x" * 321, limit, limits)
