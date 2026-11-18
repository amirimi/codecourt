"""Refusals are located to the slots they name, one finding at a time."""

from curator.services.slots import located_problems


def test_a_gate_problem_naming_several_slots_refuses_each_of_them():
    wheres = {"beat:R1.tab": "R1.tab", "beat:R3.title": "R3.title"}
    found = located_problems(["P3: beat:R1.tab types the number 2.20.0; beat:R3.title types the number 2.20.1"], wheres)
    assert found.located == {"R1.tab": ["P3: beat:R1.tab types the number 2.20.0"], "R3.title": ["P3: beat:R3.title types the number 2.20.1"]}
    assert found.unlocated == []


def test_only_a_refusal_for_length_alone_earns_another_round():
    over = located_problems(["beat R2 text has 214 characters, more than 200, once its placeholders are filled in"], {"beat R2 text": "R2.text"})
    assert over.only_length()
    mixed = located_problems(["beat R2 text has 214 characters, more than 200", "beat R2 text binds no claim"], {"beat R2 text": "R2.text"})
    assert not mixed.only_length()
