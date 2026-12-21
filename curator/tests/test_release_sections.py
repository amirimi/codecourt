from __future__ import annotations

from datetime import UTC, datetime

import pytest

from curator.domain.claims import names_someone, release_segments, says_nothing, segments
from curator.domain.evidence_text import item_around, saved_text
from curator.domain.release_notes import release_date, release_section
from curator.services.compose.reveal import named_first, names_pull, shown_before

REQUESTS = "2.20.1 (2018-11-08)\n-------------------\n\n- Fixed a bug.\n\n2.20.0 (2018-10-18)\n-------------------\n\n- Older.\n"
PACKAGING = "26.3 - 2026-08-03\n~~~~\n* Fix tags.\n\n26.2 - 2026-04-24\n~~~~\n* Older.\n\n26.0rc3 - 2026-01-15\n* Candidate.\n"
KOMBU = (
    ".. _version-5.7.0:\n\n5.7.0\n========\n:release-date: 03 November, 2026\n\n\nWhat's Changed\n~~~~~~~~~~~~~~\n- Close the client with the hub.\n\n\n"
    ".. _version-5.7.0rc1:\n\n5.7.0rc1\n========\n\n- A candidate.\n"
)
PYDANTIC = "## v2.14.4 (2026-11-19)\n\n### What's Changed\n\n#### Packaging\n\n* Bump jiter to v0.19.0.\n\n## v2.14.3 (2026-11-02)\n\n* Older.\n"
ANYIO = "**4.16.0**\n\n*New features*\n\n- Added a portal.\n\n**4.15.0**\n\n- Older.\n"
CLICK = "Version 8.4.0\n-------------\n\nReleased 2026-05-17\n\n-   Typing improvements.\n\nVersion 8.3.1\n-------------\n\n- Older.\n"
PYTEST = "pytest 9.1.0 (2026-06-13)\n=========================\n\nRemovals\n--------\n\n- Removed a hook.\n\npytest 9.0.3 (2026-04-01)\n=========================\n\n- Older.\n"
PYJWT = (
    "`v2.15.1 <https://github.com/jpadilla/pyjwt/compare/2.15.0...2.15.1>`__\n------------\n\nFixed\n~~~~~\n\n- Accept padding.\n\n"
    "`v2.15.0 <https://github.com/jpadilla/pyjwt/compare/2.14.0...2.15.0>`__\n------------\n\n- Older.\n"
)
MARSHMALLOW = "4.0.1 (2025-08-28)\n++++++++++++++++++\n\n- Fix wildcards.\n\n4.0.0 (2025-04-16)\n******************\n\n- Older.\n"


@pytest.mark.parametrize(
    ("text", "tag", "kept", "left"),
    [
        pytest.param(REQUESTS, "v2.20.1", "- Fixed a bug.", "Older", id="date-in-brackets"),
        pytest.param(PACKAGING, "26.3", "* Fix tags.", "Older", id="date-after-a-dash"),
        pytest.param(PACKAGING, "26.2", "* Older.", "Candidate", id="next-heading-is-a-candidate"),
        pytest.param(KOMBU, "v5.7.0", "- Close the client with the hub.", "A candidate", id="underlined-version-alone"),
        pytest.param(PYDANTIC, "v2.14.4", "* Bump jiter to v0.19.0.", "Older", id="markdown"),
        pytest.param(ANYIO, "4.16.0", "- Added a portal.", "Older", id="bold"),
        pytest.param(CLICK, "8.4.0", "-   Typing improvements.", "Older", id="the-word-version"),
        pytest.param(PYTEST, "9.1.0", "- Removed a hook.", "Older", id="project-name"),
        pytest.param(PYJWT, "2.15.1", "- Accept padding.", "Older", id="linked-version"),
        pytest.param(MARSHMALLOW, "4.0.1", "- Fix wildcards.", "Older", id="underline-changes"),
    ],
)
def test_a_section_holds_its_own_release_and_no_other(text: str, tag: str, kept: str, left: str):
    section = release_section(text, tag)
    assert section is not None
    body = text[section.body:section.end]
    assert kept in body
    assert left not in body
    assert not body.lstrip().startswith(section.title)
    assert section.title in text[section.start:section.body]


def test_a_section_keeps_its_own_subheadings():
    section = release_section(PYDANTIC, "v2.14.4")
    assert section is not None
    assert "#### Packaging" in PYDANTIC[section.start:section.end]


@pytest.mark.parametrize(("text", "tag"), [
    pytest.param(KOMBU, "v5.6.0", id="no-heading"),
    pytest.param("**4.6.2**\n\n- A fix.\n", "4.6.2.post1", id="longer-tag"),
    pytest.param("4.6.2.post1\n===========\n\n- A repack.\n", "4.6.2", id="shorter-tag"),
    pytest.param(KOMBU.replace("5.7.0\n====", "5.7.0x\n===="), "5.7.0", id="a-suffix"),
    pytest.param("See release 5.7.0 for the fix.\n\n- 5.7.0 is out.\n", "5.7.0", id="prose"),
    pytest.param("../docs/changelog.md\n", "5.7.0", id="pointer-to-another-file"),
])
def test_a_tag_with_no_heading_of_its_own_has_no_section(text: str, tag: str):
    assert release_section(text, tag) is None


def test_a_heading_states_its_date_in_any_style():
    assert release_date(REQUESTS, "v2.20.1") == datetime(2018, 11, 8, tzinfo=UTC)
    assert release_date(PYDANTIC, "v2.14.4") == datetime(2026, 11, 19, tzinfo=UTC)
    assert release_date(PYTEST, "9.1.0") == datetime(2026, 6, 13, tzinfo=UTC)
    assert release_date(KOMBU, "v5.7.0") is None
    assert release_date(KOMBU, "v5.6.0") is None


def said(text: str, tag: str) -> list[str]:
    section = release_section(text, tag)
    assert section is not None
    return [text[left:right] for left, right in release_segments(text, section.body, section.end)]


@pytest.mark.parametrize(("text", "tag", "sentences"), [
    pytest.param(KOMBU, "v5.7.0", ["Close the client with the hub."], id="field-subheading-and-anchor"),
    pytest.param(PYTEST, "9.1.0", ["Removed a hook."], id="underlined-subheading"),
    pytest.param(PYDANTIC, "v2.14.4", ["Bump jiter to v0.19.0."], id="markdown-subheadings"),
    pytest.param(REQUESTS, "v2.20.1", ["Fixed a bug."], id="date-in-brackets"),
])
def test_only_a_sections_sentences_can_be_quoted(text: str, tag: str, sentences: list[str]):
    assert said(text, tag) == sentences


def test_a_role_at_the_start_of_a_line_is_prose():
    text = ":issue:`607` is fixed.\n"
    assert segments(text, 0, len(text)) == ((0, len(text) - 1),)


CREDITED = (
    "## v2.12.0a1 (2025-07-26)\n\n[GitHub release](https://github.com/pydantic/pydantic/releases/tag/v2.12.0a1)\n\n"
    "* Do not implicitly convert after model validators to class methods by @Viicos in [#11957](https://github.com/pydantic/pydantic/pull/11957)\n"
    "* Thank @Viicos for the review in [#11958](https://github.com/pydantic/pydantic/pull/11958)\n\n"
    "## v2.11.0 (2025-03-27)\n\n* Older.\n"
)
AIOHTTP = "3.14.1 (2026-06-07)\n===================\n\n- Fixed a race in the connector -- by :user:`someone`.\n\n3.14.0 (2026-05-01)\n===================\n\n- Older.\n"


def test_a_credit_at_the_end_of_a_release_sentence_is_cut_off():
    assert said(CREDITED, "v2.12.0a1") == [
        "[GitHub release](https://github.com/pydantic/pydantic/releases/tag/v2.12.0a1)",
        "Do not implicitly convert after model validators to class methods",
        "Thank @Viicos for the review in [#11958](https://github.com/pydantic/pydantic/pull/11958)",
    ]
    assert said(AIOHTTP, "3.14.1") == ["Fixed a race in the connector"]


@pytest.mark.parametrize(("text", "empty"), [
    pytest.param("[GitHub release](https://github.com/pydantic/pydantic/releases/tag/v2.12.0a1)", True, id="markdown-link"),
    pytest.param("(#6644)", True, id="number"),
    pytest.param("`#759 <https://github.com/python-attrs/attrs/issues/759>`_", True, id="rst-link"),
    pytest.param("#13439", True, id="bare-number"),
    pytest.param("docs/release-notes.md", True, id="path"),
    pytest.param("Fixed a bug where redirects kept the header (#4718).", False, id="sentence"),
    pytest.param("Refactor ``tags._generic_api`` to use ``EXT_SUFFIX`` (:issue:`607`)", False, id="roles-and-words"),
])
def test_a_sentence_of_links_numbers_and_paths_says_nothing(text: str, empty: bool):
    assert says_nothing(text) is empty


def test_the_saved_source_of_a_quote_in_a_list_is_its_item_under_its_section_heading():
    notes = (
        "5.5.0rc1\n========\n:release-date: 14 October, 2024\n\n"
        + "".join(f"- Change number {index} (#{index})\n" for index in range(80))
        + "- Feature: urllib3 instead of curl (#2134)\n  It drops pycurl.\n- Last (#99)\n"
    )
    start = notes.index("Feature")
    assert saved_text(notes, [(start, start + 40)], (0, notes.index(":release"))) == (
        "5.5.0rc1\n========\n\n- Feature: urllib3 instead of curl (#2134)\n  It drops pycurl.\n"
    )


def test_the_saved_source_of_a_quote_in_prose_is_its_paragraph():
    body = "First paragraph.\n\nThe fix keeps the header.\nIt also adds a test.\n\nLast.\n"
    start = body.index("The fix")
    assert saved_text(body, [(start, start + 10)], None) == "The fix keeps the header.\nIt also adds a test.\n"


def test_a_handle_or_a_user_role_names_someone():
    assert names_someone("Thank @Viicos for the review")
    assert names_someone("Fixed a race -- by :user:`someone`.")
    assert not names_someone("Fixed a race in the connector")


def test_a_credited_sentence_keeps_the_rest_of_its_item_for_finding_its_pull_request():
    section = release_section(CREDITED, "v2.12.0a1")
    assert section is not None
    left, right = release_segments(CREDITED, section.body, section.end)[1]
    assert "#11957" in item_around(CREDITED, left, right)
    assert "#11958" not in item_around(CREDITED, left, right)


ATTRS = """21.1.0 (2021-05-06)
-------------------

- Added forgotten ``attr.Attribute.evolve()`` to type stubs.
  `#752 <https://github.com/python-attrs/attrs/issues/752>`_
- ``attrs.evolve()`` now works recursively with nested ``attrs`` classes.
  `#759 <https://github.com/python-attrs/attrs/issues/759>`_
"""


def test_a_sentence_finds_the_pull_request_its_item_names_on_the_next_line():
    left = ATTRS.index("``attrs.evolve()``")
    right = ATTRS.index("classes.") + len("classes.")
    assert "#759" in item_around(ATTRS, left, right)
    assert "#752" not in item_around(ATTRS, left, right)


def test_a_sentence_outside_a_list_finds_only_its_own_line():
    text = "Intro line.\nSee #12 for details.\nNothing about #13.\n"
    left = text.index("See")
    assert item_around(text, left, left + 3) == "See #12 for details."


def test_a_spoken_sentence_goes_before_a_bare_link_that_names_the_pull_request():
    assert named_first([4, 5], [2, 3, 4, 5], {5}) == [4, 5, 2, 3]
    assert named_first([5, 4], [2, 4, 5], {5}) == [4, 5, 2]


def test_a_pull_request_number_matches_whole():
    assert names_pull("Fixed it in [#11957](https://example.org)", ("#11957",))
    assert not names_pull("Fixed it in #119570", ("#11957",))
    assert not names_pull("Fixed it in #1195", ("#11957",))


def test_a_sentence_the_title_holds_was_shown_before_the_decision():
    title = "Do not implicitly convert after model validators to class methods"
    assert shown_before("Do not implicitly convert after model validators to class methods", title)
    assert not shown_before("Feature: urllib3 instead of curl (#2134)", "Feature: urllib3 instead of curl")
    assert not shown_before("Anything", None)
