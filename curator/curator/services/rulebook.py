"""The rulebook rendered from its rule records: each prompt from its template, and section 10's gate tables.

A template names the rules it states with a marker line, `<!-- rules <style>: <id> <id> ... -->`, in the order it
states them. `list` writes `- <id>. <words>`, `bullets` writes `- <words>`, both with the prompt's own words for the
rule and continuation lines indented by two spaces. `table` writes a row of the id in backticks and the rule's
requirement.
"""

from __future__ import annotations

import re
from importlib.resources import files
from typing import assert_never

from curator.domain.rules import RULES, Rule, RuleGroup, rule

MARKER = re.compile(r"^<!-- rules (list|bullets|table): ([^>]+) -->$", re.MULTILINE)
CONTINUATION = "\n  "
PROMPTS = ("frame", "review_blind", "reveal", "review_reveal", "editorial")
GATE_GROUPS: tuple[RuleGroup, ...] = ("central_claim", "sources", "code", "time", "prose", "catalogue", "family", "revised", "adapter")
TABLE_HEAD = "| Gate | Rule | By |\n| --- | --- | --- |"


def prompt_words(found: Rule, prompt: str) -> str:
    words = next((text for name, text in found.prompts.items() if name == prompt), None)
    assert words is not None, f"{found.id} has no words for the {prompt} prompt"
    return words.replace("\n", CONTINUATION)


def rendered_marker(prompt: str, style: str, ids: tuple[str, ...]) -> str:
    rules = tuple(rule(rule_id) for rule_id in ids)
    match style:
        case "list":
            return "\n".join(f"- {found.id}. {prompt_words(found, prompt)}" for found in rules)
        case "bullets":
            return "\n".join(f"- {prompt_words(found, prompt)}" for found in rules)
        case "table":
            return "\n".join(f"| `{found.id}` | {found.requires} |" for found in rules)
        case _:
            raise AssertionError(f"the {prompt} template asks for an unknown rule style {style}")


def marked_ids(template: str) -> tuple[str, ...]:
    return tuple(rule_id for found in MARKER.finditer(template) for rule_id in found.group(2).split())


def render(prompt: str, template: str) -> str:
    return MARKER.sub(lambda found: rendered_marker(prompt, found.group(1), tuple(found.group(2).split())), template)


def template(prompt: str) -> str:
    return files("curator").joinpath("prompts", f"{prompt}.md").read_text()


def prompt(name: str) -> str:
    """The prompt the model is sent: its template with every rule marker rendered."""
    return render(name, template(name))


def enforced_by(found: Rule) -> str:
    return ", ".join(found.by)


def gate_table(group: RuleGroup) -> str:
    match group:
        case "central_claim" | "sources" | "code" | "time" | "prose" | "catalogue" | "family" | "revised" | "adapter":
            rows = [f"| {found.id} | {found.requires} | {enforced_by(found)} |" for found in RULES if found.group == group]
            return "\n".join([TABLE_HEAD, *rows])
        case "blind_review" | "second_review" | "editorial":
            raise AssertionError(f"{group} rules are stated in prompts and have no gate table")
        case _:
            assert_never(group)
