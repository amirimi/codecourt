"""Refusals are located to the slots they name, one finding at a time."""

from curator.services.slots import located_problems


def test_a_gate_problem_naming_several_slots_refuses_each_of_them():
    wheres = {"beat:R1.tab": "R1.tab", "beat:R3.title": "R3.title"}
    found = located_problems(["P3: beat:R1.tab types the number 2.20.0; beat:R3.title types the number 2.20.1"], wheres)
    assert found.located == {"R1.tab": ["P3: beat:R1.tab types the number 2.20.0"], "R3.title": ["P3: beat:R3.title types the number 2.20.1"]}
    assert found.unlocated == []
