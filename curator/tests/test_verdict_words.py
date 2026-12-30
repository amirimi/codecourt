"""Gate T4's reading of the prose before a decision: a listed word is refused outside the pull request's own title."""

import pytest

from curator.domain.gates.timeline import verdict_word_problems
from curator.domain.plan_reading import Shown

WORDS = ("bug", "fix", "revert")
CODE_TITLE = "fix `model_construct` with `validation_alias`"


def shown(text: str) -> tuple[Shown, ...]:
    return (Shown(where="entry.title", text=text, sentence=None, cites=()),)


@pytest.mark.parametrize("title", ["Fix router matching pre-encoded URLs", CODE_TITLE, "Revert `fix` for `bug`"])
def test_the_pull_requests_own_title_may_hold_a_listed_word(title):
    assert verdict_word_problems(title, shown(title), WORDS) == []


def test_a_listed_word_beside_the_title_is_refused():
    assert verdict_word_problems(CODE_TITLE, shown(f"{CODE_TITLE} hides a bug"), WORDS) == ["entry.title says 'bug' before the decision"]


def test_a_listed_word_inside_code_is_allowed():
    assert verdict_word_problems(CODE_TITLE, shown("The change calls `fix` on each field."), WORDS) == []


def test_a_listed_word_is_refused_when_the_cut_has_no_title():
    assert verdict_word_problems(None, shown("fix the default"), WORDS) == ["entry.title says 'fix' before the decision"]
