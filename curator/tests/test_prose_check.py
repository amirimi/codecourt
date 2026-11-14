"""The word runs T3 compares: content words only, so a single letter such as the `f` of "f-string" never joins a run."""

from curator.domain.prose_check import content_words, word_pairs


def test_single_letters_and_stop_words_are_not_content_words():
    assert content_words("Use an f-string for the messages") == ("use", "string", "message")


def test_a_run_never_starts_at_a_single_letter():
    assert ("f", "string") not in word_pairs("format it with an f string")
