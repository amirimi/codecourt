"""One record per rule: the prompts and section 10's gate tables are rendered from the records, the prompts byte for
byte as they were recorded against, and no rule id appears in code, a prompt or the docs without a record."""

import hashlib
import re
from typing import get_args

import pytest

from curator.domain.contracts import EditorialFlagKind
from curator.domain.drafts import BlindRule, RevealRule
from curator.domain.families import REGISTRY
from curator.domain.gates.registry import GATES
from curator.domain.outcome import UNIVERSAL_GATES, GateId
from curator.domain.rules import BY_ID, RULES, rule_ids
from curator.services.rulebook import GATE_GROUPS, PROMPTS, gate_table, marked_ids, prompt, render, template
from tests.conftest import PACKAGE

RECORDED_PROMPTS = {
    "editorial": "3a3690782f289842ee104e93039655045d49027681a0106c426cdcee1aa9060b",
    "frame": "434a549ab501b355408853dd7b1543f6dc15c9a0c3a2eda6ee0e223149955890",
    "reveal": "4689921976e47df0545fea45dac2e69b811c450dc9f4ee5f623458a47aedd541",
    "review_blind": "5c7a18bb12b448435fa91262e7bfc7b97071432e98b027f6850a85cd06429a2b",
    "review_reveal": "ba82d76d3f527800150c51b13705d84bd7a6564558f21c3b356136945a7982be",
}
HEADINGS = {
    "central_claim": "### The central claim",
    "sources": "### Sources",
    "code": "### Code",
    "time": "### Time",
    "prose": "### Prose",
    "catalogue": "### The catalogue",
    "family": "### The lineage family",
    "revised": "### The revised family",
    "adapter": "### The adapter: `codecourt_case`",
}
NAMED_IN_CODE = re.compile(r"""(?:verdict\(|GateResult\(id=)["']([A-Z][0-9]+)["']""")
TABLE_ROW = re.compile(r"^\| ([A-Z][0-9]+) \|", re.MULTILINE)


def gates_section(codecourt) -> str:
    text = (codecourt.root / "docs" / "curator.md").read_text()
    return text[text.index("## 10. Gates") : text.index("## 11. Journey quality")]


@pytest.mark.parametrize("name", PROMPTS)
def test_each_prompt_renders_byte_for_byte_as_the_recorded_replies_were_asked(name):
    assert hashlib.sha256(prompt(name).encode()).hexdigest() == RECORDED_PROMPTS[name]


@pytest.mark.parametrize("group", GATE_GROUPS)
def test_each_gate_table_in_the_docs_is_the_one_its_records_render(group, codecourt):
    section = gates_section(codecourt)
    start = section.index(f"{HEADINGS[group]}\n")
    following = section.find("\n### ", start + 1)
    if following == -1:
        following = len(section)
    assert gate_table(group) in section[start:following]


def test_the_docs_gate_tables_name_exactly_the_gate_records(codecourt):
    named = set(TABLE_ROW.findall(gates_section(codecourt)))
    assert named == {found.id for found in RULES if found.group in GATE_GROUPS}


def test_every_rule_id_the_code_names_has_a_record():
    named = set(GATES) | set(get_args(GateId)) | set(UNIVERSAL_GATES)
    named |= {gate for family in REGISTRY.families.values() for gate in family.gates}
    named |= {found for path in PACKAGE.rglob("*.py") for found in NAMED_IN_CODE.findall(path.read_text())}
    assert named - set(BY_ID) == set()


def test_the_reply_schemas_offer_exactly_the_recorded_review_rules_and_flags():
    assert get_args(BlindRule) == rule_ids("blind_review")
    assert get_args(RevealRule) == rule_ids("second_review")
    assert get_args(EditorialFlagKind) == rule_ids("editorial")


def test_every_rule_a_prompt_has_words_for_is_stated_by_that_prompt():
    for found in RULES:
        for name in found.prompts:
            assert found.id in marked_ids(template(name)), f"{found.id} has words for {name}, which never states it"


def test_a_template_naming_a_rule_without_a_record_is_refused():
    with pytest.raises(AssertionError, match="B9 has no rule record"):
        render("review_blind", "<!-- rules list: B9 -->")


def test_a_template_naming_a_rule_without_words_for_it_is_refused():
    with pytest.raises(AssertionError, match="U1 has no words for the review_blind prompt"):
        render("review_blind", "<!-- rules list: U1 -->")
