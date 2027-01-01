"""Correction links between two merged pull requests, read from their text (`curator search`)."""

from datetime import UTC, datetime, timedelta

import pytest

from curator.domain.corrections import (
    Link,
    MergedPull,
    PullIndex,
    cited,
    copied_from,
    issue_links,
    mentioned_issues,
    named_links,
    pair_key,
    parsed_key,
    revert_links,
)

REPOSITORY = "example/pkg"
START = datetime(2024, 1, 1, tzinfo=UTC)


def pull(number: int, days: int, title: str = "Change", body: str = "") -> MergedPull:
    return MergedPull(number=number, title=title, body=body, labels=(), merged_at=START + timedelta(days=days), merge_commit=f"{number:x}".ljust(40, "a"), head=f"{number:x}".ljust(40, "b"))


INTRODUCER = pull(12, 0, "Strip leading slashes")
INDEX = PullIndex(pulls=(INTRODUCER, pull(30, 5)))


def test_a_reference_is_a_number_a_url_to_this_repository_or_a_commit_sha():
    found = cited(f"see #7, {REPOSITORY}#8, https://github.com/{REPOSITORY}/pull/9 and https://github.com/{REPOSITORY}/issues/10 at 1234abcd", REPOSITORY)
    assert found.numbers == frozenset({7, 8, 9, 10})
    assert found.shas == frozenset({"1234abcd"})


def test_a_reference_to_another_repository_does_not_count():
    found = cited("other/repo#7 and https://github.com/other/repo/pull/8", REPOSITORY)
    assert found.numbers == frozenset()


def test_a_named_link_needs_a_correction_word_on_the_line_that_names_the_earlier_pull():
    later = pull(40, 30, "Fix stripping", "This fixes a regression from #12.\nRelated to #30.")
    assert named_links(later, "", INDEX, REPOSITORY) == (Link(kind="named", earlier=12, later=40, evidence="This fixes a regression from #12.", issue=None),)


def test_a_named_link_resolves_a_cited_sha_to_its_pull():
    later = pull(40, 30, "Fix stripping", f"Broke in {INTRODUCER.merge_commit[:10]}")
    assert [link.earlier for link in named_links(later, "", INDEX, REPOSITORY)] == [12]


def test_a_pull_never_links_to_itself():
    later = pull(40, 30, "Fix regression (#40)")
    assert named_links(later, "", PullIndex(pulls=(INTRODUCER, later)), REPOSITORY) == ()


def test_a_revert_links_through_its_commit_message_or_the_body_github_writes():
    later = pull(41, 30, 'Revert "Strip leading slashes"')
    by_message = revert_links(later, f"This reverts commit {INTRODUCER.merge_commit[:12]}.", INDEX, REPOSITORY)
    assert by_message == (Link(kind="revert", earlier=12, later=41, evidence=f"This reverts commit {INTRODUCER.merge_commit[:12]}.", issue=None),)
    by_body = revert_links(pull(42, 30, 'Revert "Strip"', f"Reverts {REPOSITORY}#12"), "Merge pull request #42", INDEX, REPOSITORY)
    assert [link.earlier for link in by_body] == [12]


def test_the_issues_a_fix_names_exclude_merged_pulls_and_itself():
    later = pull(40, 30, "Preserve leading slashes (#40)", "Fixes issue #6711 where URLs broke. See #12.")
    assert mentioned_issues(later, "", INDEX, REPOSITORY) == (6711,)


def test_an_issue_links_the_fix_to_the_pull_its_text_blames():
    later = pull(40, 30, "Preserve leading slashes")
    text = f"breaking aws s3 usage\nrequests 2.32.0 introduced a change https://github.com/{REPOSITORY}/pull/12 that strips double /."
    assert issue_links(later, 6711, text, INDEX, REPOSITORY) == (
        Link(kind="issue", earlier=12, later=40, evidence=f"requests 2.32.0 introduced a change https://github.com/{REPOSITORY}/pull/12 that strips double /.", issue=6711),
    )


def test_an_issue_that_names_a_pull_without_blaming_it_links_nothing():
    assert issue_links(pull(40, 30), 6711, "See #12 for background.", INDEX, REPOSITORY) == ()


@pytest.mark.parametrize(
    "title",
    [
        "[PR #12/a47a63e0 backport][3.14] Strip slashes",
        "Backport #12 from `main` to `stable` branch",
        "Strip slashes (#12)",
        "Strip slashes (#12) (#40)",
    ],
)
def test_a_pull_is_a_copy_when_its_title_names_an_earlier_merged_pull_and_backports_or_repeats_it(title):
    earlier = pull(12, 0, "Strip slashes")
    later = pull(40, 1, title)
    assert copied_from(later, PullIndex(pulls=(earlier, later))) == (12,)


@pytest.mark.parametrize("title", ["Backport #99 from `main`", "Revert \"Strip slashes\" (#12)", "Strip slashes", "Strip slashes again (#12)", "Fix the backport of the parser"])
def test_a_pull_is_no_copy_when_its_original_never_merged_or_its_title_says_something_else(title):
    earlier = pull(12, 0, "Strip slashes")
    later = pull(40, 1, title)
    assert copied_from(later, PullIndex(pulls=(earlier, later))) == ()


def test_a_backported_revert_copies_the_revert_and_not_the_change_it_undoes():
    undone, revert = pull(12, 0, "Strip slashes"), pull(20, 1, "Undo the slash change")
    copy = pull(40, 2, '[Backport #20] Revert "Strip slashes (#12)"')
    assert copied_from(copy, PullIndex(pulls=(undone, revert, copy))) == (20,)


def test_a_revert_of_a_backport_is_no_copy():
    original = pull(12, 0, "Strip slashes")
    later = pull(40, 1, 'Revert "[PR #12/a47a63e0 backport][3.14] Strip slashes"')
    assert copied_from(later, PullIndex(pulls=(original, later))) == ()


def test_an_original_is_no_copy_of_a_pull_merged_after_it():
    first, second = pull(12, 0, "Strip slashes"), pull(40, 1, "Strip slashes (#12)")
    assert copied_from(first, PullIndex(pulls=(first, second))) == ()


def test_a_pair_key_names_the_function_and_both_commits_and_reads_back():
    key = pair_key("pkg/mod.py", "Client.send", "a" * 40, "b" * 40)
    assert key == f"pkg/mod.py::Client.send@{'a' * 40}..{'b' * 40}"
    assert parsed_key(key) == ("pkg/mod.py", "Client.send", ("a" * 40, "b" * 40))
    assert parsed_key("pkg/mod.py::Client.send") == ("pkg/mod.py", "Client.send", None)
