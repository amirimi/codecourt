"""Refusals located to slots, for repair (section 9, "Repair"). Every check and review names what it refuses, and
these functions map that to the one slot it is in, so a repair round rewrites that slot alone. A refusal no slot holds
is left unlocated, and the round rewrites every slot."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

WHITESPACE = re.compile(r"\s+")
EDGE = re.compile(r"^[\W_]+|[\W_]+$")
SHORTEST_MATCHED_CITE = 6
GATE_PREFIX = re.compile(r"^([A-Z][0-9]+: )")


LENGTH_REFUSAL = "characters, more than"


@dataclass
class Refusals:
    """Reasons by slot, and the reasons no slot holds."""

    located: dict[str, list[str]] = field(default_factory=dict)
    unlocated: list[str] = field(default_factory=list)

    def add(self, slot: str, reason: str) -> None:
        self.located.setdefault(slot, []).append(reason)

    def extend(self, other: Refusals) -> None:
        for slot, reasons in other.located.items():
            for reason in reasons:
                self.add(slot, reason)
        self.unlocated.extend(other.unlocated)

    def empty(self) -> bool:
        return not self.located and not self.unlocated

    def slots(self, every: Iterable[str]) -> frozenset[str]:
        """The slots a repair round rewrites: those refused, or every slot when a refusal is unlocated."""
        if self.unlocated:
            return frozenset(every)
        return frozenset(self.located)

    def reasons(self) -> list[str]:
        return [*self.unlocated, *(f"{slot}: {reason}" for slot, reasons in self.located.items() for reason in reasons)]

    def only_length(self) -> bool:
        """Whether every refusal is a slot over its character limit, which code checks and a repair can always fix."""
        found = [reason for reasons in self.located.values() for reason in reasons]
        return bool(found) and not self.unlocated and all(LENGTH_REFUSAL in reason for reason in found)


def plain(text: str) -> str:
    return EDGE.sub("", WHITESPACE.sub(" ", text.replace("`", "")).strip().lower())


def cited_slots(cites: Iterable[str], texts: dict[str, str]) -> list[str]:
    """The slots whose text holds a cited span, or is held by it, in the order the texts are given."""
    found = []
    for slot, text in texts.items():
        shown = plain(text)
        for cite in cites:
            quoted = plain(cite)
            if len(quoted) < SHORTEST_MATCHED_CITE or not shown:
                continue
            if quoted in shown or (len(shown) >= SHORTEST_MATCHED_CITE and shown in quoted):
                found.append(slot)
                break
    return found


def problem_slot(problem: str, wheres: dict[str, str]) -> str | None:
    """The slot whose `where` the problem names, the longest `where` first."""
    for where in sorted(wheres, key=len, reverse=True):
        if where in problem:
            return wheres[where]
    return None


def parts(problem: str) -> list[str]:
    """A gate's problem split into its findings, each kept under the gate's id: `P3: a; b` gives `P3: a` and `P3: b`."""
    found = GATE_PREFIX.match(problem)
    if found is None:
        return [problem]
    return [f"{found.group(1)}{part}" for part in problem[found.end(1):].split("; ")]


def located_problems(problems: Iterable[str], wheres: dict[str, str]) -> Refusals:
    found = Refusals()
    for problem in (part for whole in problems for part in parts(whole)):
        slot = problem_slot(problem, wheres)
        if slot is None:
            found.unlocated.append(problem)
        else:
            found.add(slot, problem)
    return found
