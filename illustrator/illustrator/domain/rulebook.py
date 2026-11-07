"""The rulebook in docs/illustrating.md, read into rules so the brief can carry it and every rule's enforcer can be
checked."""

from __future__ import annotations

import re
from typing import Literal

from illustrator.domain.frozen import Frozen


Enforcer = Literal["check", "review", "undrawn"]
ENFORCERS: tuple[Enforcer, ...] = ("check", "review", "undrawn")
VERSION = re.compile(r"^Rulebook version: (\d+)$", re.MULTILINE)
HEADING = re.compile(r"^## (R\d+)\. (.+)$", re.MULTILINE)
FIELD = re.compile(r"^- \*\*(Why|Good|Bad|Enforced by):\*\* (.+)$", re.MULTILINE)


class RulebookError(ValueError):
    pass


class Rule(Frozen):
    id: str
    statement: str
    meaning: str
    why: str
    good: str
    bad: str
    enforced_by: tuple[Enforcer, ...]


class Rulebook(Frozen):
    version: int
    rules: tuple[Rule, ...]
    text: str

    def rule(self, rule_id: str) -> Rule | None:
        return next((rule for rule in self.rules if rule.id == rule_id), None)

    def enforced_by(self, enforcer: Enforcer) -> tuple[str, ...]:
        return tuple(rule.id for rule in self.rules if enforcer in rule.enforced_by)


def enforcer(value: str, rule_id: str) -> Enforcer:
    for known in ENFORCERS:
        if value == known:
            return known
    raise RulebookError(f"{rule_id} names the enforcer {value!r}. Use check, review or undrawn.")


def parse_rule(rule_id: str, statement: str, body: str) -> Rule:
    fields = dict(FIELD.findall(body))
    missing = [name for name in ("Why", "Good", "Bad", "Enforced by") if name not in fields]
    if missing:
        raise RulebookError(f"{rule_id} has no {missing[0]}.")
    meaning = body.split("\n- **", 1)[0].strip()
    if not meaning:
        raise RulebookError(f"{rule_id} says nothing under its heading.")
    return Rule(
        id=rule_id,
        statement=statement,
        meaning=meaning,
        why=fields["Why"],
        good=fields["Good"],
        bad=fields["Bad"],
        enforced_by=tuple(enforcer(value.strip(), rule_id) for value in fields["Enforced by"].split(",")),
    )


def parse_rulebook(text: str) -> Rulebook:
    version = VERSION.search(text)
    if version is None:
        raise RulebookError("The rulebook states no version.")
    headings = list(HEADING.finditer(text))
    rules = []
    for index, heading in enumerate(headings):
        end = len(text)
        if index + 1 < len(headings):
            end = headings[index + 1].start()
        rules.append(parse_rule(heading.group(1), heading.group(2), text[heading.end() : end]))
    if len({rule.id for rule in rules}) != len(rules):
        raise RulebookError("The rulebook repeats a rule id.")
    return Rulebook(version=int(version.group(1)), rules=tuple(rules), text=text)
