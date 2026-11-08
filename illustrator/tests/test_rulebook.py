import pytest

from illustrator.domain.checks import CHECKED_RULES
from illustrator.domain.review import REVIEWED_RULES
from illustrator.domain.rulebook import RulebookError, parse_rulebook


def test_the_rulebook_holds_twelve_rules_each_with_every_part(repository):
    rulebook = repository.rulebook()
    assert rulebook.version == 3
    assert [rule.id for rule in rulebook.rules] == [f"R{number}" for number in range(1, 13)]
    for rule in rulebook.rules:
        assert rule.statement and rule.meaning and rule.why and rule.good and rule.bad and rule.enforced_by


def test_every_rule_has_an_enforcer_that_exists(repository):
    rulebook = repository.rulebook()
    assert set(rulebook.enforced_by("check")) == set(CHECKED_RULES)
    assert set(rulebook.enforced_by("review")) == set(REVIEWED_RULES)
    assert rulebook.enforced_by("undrawn") == ("R12",)


def test_a_rule_with_a_missing_part_or_an_unknown_enforcer_is_refused():
    base = "Rulebook version: 1\n\n## R1. Draw it.\n\nMeans this.\n\n- **Why:** w\n- **Good:** g\n- **Bad:** b\n- **Enforced by:** {}\n"
    with pytest.raises(RulebookError, match="enforcer 'owner'"):
        parse_rulebook(base.format("owner"))
    with pytest.raises(RulebookError, match="no Why"):
        parse_rulebook(base.format("check").replace("- **Why:** w\n", ""))
    with pytest.raises(RulebookError, match="no version"):
        parse_rulebook(base.format("check").replace("Rulebook version: 1", ""))
