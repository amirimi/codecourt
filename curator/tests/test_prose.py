"""Placeholders render from typed fields, refuse anything outside the episode, and sentences count as the loader does."""

from datetime import UTC, datetime

from curator.domain.prose import PlaceholderContext, Refused, render, sentence_count
from tests.conftest import CURATOR


CONTEXT = PlaceholderContext(
    project="Requests",
    pulls=frozenset({4718, 4851}),
    issues=frozenset({4850}),
    releases=frozenset({"v2.20.0", "v2.20.1"}),
    events={
        "E1": datetime(2018, 10, 18, tzinfo=UTC),
        "E2": datetime(2018, 10, 29, 5, 18, tzinfo=UTC),
        "E3": datetime(2018, 10, 29, 12, 48, tzinfo=UTC),
    },
    advisories={"A1": "CVE-2018-18074"},
)


def test_references_capitalise_at_a_sentence_start_and_not_elsewhere():
    rendered = render("{pr:4851} closes {issue:4850}. {interval:E1,E2}, {release:v2.20.1} shipped.", CONTEXT)
    assert rendered == "Pull request 4851 closes issue 4850. Eleven days later, Requests 2.20.1 shipped."


def test_dates_intervals_and_advisories_render_in_the_house_style():
    assert render("It merged on {date:E3}, {interval:E2,E3}.", CONTEXT) == "It merged on 29 October 2018, the same day."
    assert render("{advisory:A1} names it.", CONTEXT) == "CVE-2018-18074 names it."


def test_a_reference_outside_the_episode_refuses_the_template():
    refused = render("{issue:9999} reported it.", CONTEXT)
    assert isinstance(refused, Refused)
    assert "{issue:9999}" in refused.problems[0]


def test_an_unknown_kind_a_backward_interval_and_a_stray_brace_are_refused():
    assert isinstance(render("{commit:abc} did it.", CONTEXT), Refused)
    assert isinstance(render("{interval:E3,E1} later.", CONTEXT), Refused)
    assert isinstance(render("A dict {x} here.", CONTEXT), Refused)


def test_sentences_are_counted_as_the_loader_counts_them():
    assert sentence_count("One. Two.") == 2
    assert sentence_count("It calls `urlparse(url). Port` here.") == 1
    assert sentence_count("Version 2.20.1 shipped. it continued.") == 1
    assert sentence_count("Inline code is masked first. `code` follows.") == 1


def test_the_sentence_rule_is_the_loaders_own():
    practice = (CURATOR.parent / "app" / "practice.py").read_text()
    assert 'SENTENCE_END = re.compile(r"[.?!](?=\\s+[A-Z`])")' in practice
    assert 'INLINE_CODE = re.compile(r"`[^`]*`")' in practice
