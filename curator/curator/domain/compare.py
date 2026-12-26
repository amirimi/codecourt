"""The comparator: N builds of one run matched element by element, each difference given its kind, and a verdict.

Elements are matched by identities code fixed before the model answered: a journey by its seed and family, a decision
by its cut, an option by its role, a beat by its skeleton id with its phase and event, a slot by its name, a claim by
its id, a citation by its version, and a gate by its rule id. Run ids, plan ids, timestamps and anything derived from
generated text are never compared. Only complete builds are compared, each against the first complete one.

A difference decides the verdict when it adds or removes an option, beat, slot, claim or cited version, or changes an
outcome, stop, gate result, templated slot, editorial flag kind or kept hunk. The same version cited at other lines, a
new order, a different sentence count and different phrasing are reported and decide nothing.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from curator.domain.contracts import Frozen
from curator.domain.runs import CitationRecord, JourneyRecord, RunManifest, SlotRecord

BuildState = Literal["complete", "spent_out", "store_miss", "model_limited"]
DifferenceKind = Literal["added", "removed", "changed", "reordered", "narrowed", "widened"]
Verdict = Literal["agree", "disagree", "incomplete"]
Standing = Literal["stable", "moved", "unsettled"]
ABSENT = "absent"


class BuildRecord(Frozen):
    """One build of an eval: its number, its state, what stopped it when it did not complete, and its journeys."""

    build: int
    state: BuildState
    detail: str
    journeys: tuple[JourneyRecord, ...]


class Difference(Frozen):
    """How one build's element differs from the baseline build's, with both values as text."""

    build: int
    journey: str
    field: str
    kind: DifferenceKind
    baseline: str
    found: str
    decides: bool


class Comparison(Frozen):
    baseline: int | None
    compared: tuple[int, ...]
    differences: tuple[Difference, ...]
    verdict: Verdict


class FieldStanding(Frozen):
    """One field's value in every build of two evals, and whether it held, moved or never settled."""

    field: str
    earlier: tuple[str, ...]
    later: tuple[str, ...]
    standing: Standing


def manifest_build(build: int, manifest: RunManifest, state: BuildState, detail: str) -> BuildRecord:
    """A build of an eval from its run manifest. The manifest's id, times and hashes stay behind, so they never count
    as a difference."""
    return BuildRecord(build=build, state=state, detail=detail, journeys=manifest.journeys)


def journey_key(record: JourneyRecord) -> str:
    return f"{record.seed} {record.family}"


class Differences:
    """The differences of one build's journey from the baseline's, as they are found."""

    def __init__(self, build: int, journey: str) -> None:
        self.build = build
        self.journey = journey
        self.found: list[Difference] = []

    def add(self, field: str, kind: DifferenceKind, baseline: str, found: str, decides: bool) -> None:
        self.found.append(Difference(build=self.build, journey=self.journey, field=field, kind=kind, baseline=baseline, found=found, decides=decides))

    def value(self, field: str, baseline: str, found: str, decides: bool) -> None:
        if baseline != found:
            self.add(field, "changed", baseline, found, decides)

    def members(self, field: str, baseline: Iterable[str], found: Iterable[str]) -> None:
        """Each member one side holds and the other lacks, which always decides, then a new order of the same members,
        which never does."""
        before, after = list(baseline), list(found)
        for member in sorted(set(after) - set(before)):
            self.add(field, "added", ABSENT, member, True)
        for member in sorted(set(before) - set(after)):
            self.add(field, "removed", member, ABSENT, True)
        if set(before) == set(after) and before != after:
            self.add(field, "reordered", ", ".join(before), ", ".join(after), False)


def lines_of(citations: Iterable[CitationRecord]) -> frozenset[int]:
    return frozenset(line for citation in citations for line in range(citation.start, citation.end + 1))


def citation_kind(baseline: frozenset[int], found: frozenset[int]) -> DifferenceKind:
    if found < baseline:
        return "narrowed"
    if found > baseline:
        return "widened"
    return "changed"


def span_text(citations: Iterable[CitationRecord]) -> str:
    return ", ".join(f"{citation.start}-{citation.end}" for citation in citations)


def compare_citations(differences: Differences, field: str, baseline: tuple[CitationRecord, ...], found: tuple[CitationRecord, ...]) -> None:
    by_version_before = {citation.version for citation in baseline}
    by_version_after = {citation.version for citation in found}
    differences.members(f"{field} versions", sorted(by_version_before), sorted(by_version_after))
    for version in sorted(by_version_before & by_version_after):
        before = tuple(citation for citation in baseline if citation.version == version)
        after = tuple(citation for citation in found if citation.version == version)
        if before != after:
            kind = citation_kind(lines_of(before), lines_of(after))
            differences.add(f"{field} lines of {version}", kind, span_text(before), span_text(after), False)


def compare_slot(differences: Differences, baseline: SlotRecord, found: SlotRecord) -> None:
    field = f"slot {baseline.name}"
    differences.members(f"{field} claims", baseline.claims, found.claims)
    compare_citations(differences, field, baseline.citations, found.citations)
    differences.value(f"{field} sentences", str(baseline.sentences), str(found.sentences), False)


def compare_structure(differences: Differences, baseline: JourneyRecord, found: JourneyRecord) -> None:
    differences.value("outcome", baseline.outcome, found.outcome, True)
    differences.value("stop", baseline.stopped or ABSENT, found.stopped or ABSENT, True)
    before_decisions = {decision.cut: decision for decision in baseline.decisions}
    after_decisions = {decision.cut: decision for decision in found.decisions}
    differences.members("decisions", list(before_decisions), list(after_decisions))
    for cut in sorted(before_decisions.keys() & after_decisions.keys()):
        before_options = {option.role: option for option in before_decisions[cut].options}
        after_options = {option.role: option for option in after_decisions[cut].options}
        differences.members(f"decision {cut} options", list(before_options), list(after_options))
        for role in sorted(before_options.keys() & after_options.keys()):
            differences.members(f"option {role} kept hunks", [str(hunk) for hunk in before_options[role].hunks], [str(hunk) for hunk in after_options[role].hunks])
    differences.members("beats", [f"{beat.id} {beat.phase} {beat.event}" for beat in baseline.beats], [f"{beat.id} {beat.phase} {beat.event}" for beat in found.beats])
    before_gates = {gate.id: gate.passed for gate in baseline.gates}
    after_gates = {gate.id: gate.passed for gate in found.gates}
    differences.members("gates", sorted(before_gates), sorted(after_gates))
    for gate in sorted(before_gates.keys() & after_gates.keys()):
        differences.value(f"gate {gate}", passed_text(before_gates[gate]), passed_text(after_gates[gate]), True)
    differences.members("templated slots", sorted(baseline.templated), sorted(found.templated))
    differences.members("editorial flags", sorted(set(baseline.flags)), sorted(set(found.flags)))


def compare_content(differences: Differences, baseline: JourneyRecord, found: JourneyRecord) -> None:
    before = {slot.name: slot for slot in baseline.slots}
    after = {slot.name: slot for slot in found.slots}
    differences.members("slots", sorted(before), sorted(after))
    for name in sorted(before.keys() & after.keys()):
        compare_slot(differences, before[name], after[name])


def passed_text(passed: bool) -> str:
    if passed:
        return "passed"
    return "failed"


def compare_journey(build: int, journey: str, baseline: JourneyRecord | None, found: JourneyRecord | None) -> list[Difference]:
    differences = Differences(build, journey)
    if baseline is None:
        differences.add("journey", "added", ABSENT, journey, True)
    elif found is None:
        differences.add("journey", "removed", journey, ABSENT, True)
    else:
        compare_structure(differences, baseline, found)
        compare_content(differences, baseline, found)
    return differences.found


def compare_builds(baseline: BuildRecord, found: BuildRecord) -> list[Difference]:
    before = {journey_key(record): record for record in baseline.journeys}
    after = {journey_key(record): record for record in found.journeys}
    return [difference for key in sorted(before.keys() | after.keys()) for difference in compare_journey(found.build, key, before.get(key), after.get(key))]


def compare(builds: tuple[BuildRecord, ...]) -> Comparison:
    """Every complete build against the first complete one. Fewer complete builds than builds is `incomplete`, whatever
    the complete ones show."""
    complete = [build for build in builds if build.state == "complete"]
    if not complete:
        return Comparison(baseline=None, compared=(), differences=(), verdict="incomplete")
    baseline = complete[0]
    differences = tuple(difference for build in complete[1:] for difference in compare_builds(baseline, build))
    verdict: Verdict = "agree"
    if len(complete) < len(builds):
        verdict = "incomplete"
    elif any(difference.decides for difference in differences):
        verdict = "disagree"
    return Comparison(baseline=baseline.build, compared=tuple(build.build for build in complete), differences=differences, verdict=verdict)


def joined(values: Iterable[str]) -> str:
    return ", ".join(values) or ABSENT


def journey_fields(record: JourneyRecord) -> dict[str, str]:
    """Every field of a journey that decides a verdict, by name, each set written in sorted order."""
    key = journey_key(record)
    fields = {f"{key} | outcome": record.outcome, f"{key} | stop": record.stopped or ABSENT}
    for decision in record.decisions:
        fields[f"{key} | decision {decision.cut} | options"] = joined(sorted(option.role for option in decision.options))
        for option in decision.options:
            fields[f"{key} | option {option.role} | kept hunks"] = joined(str(hunk) for hunk in option.hunks)
    fields[f"{key} | beats"] = joined(sorted(f"{beat.id} {beat.phase} {beat.event}" for beat in record.beats))
    for gate in record.gates:
        fields[f"{key} | gate {gate.id}"] = passed_text(gate.passed)
    fields[f"{key} | templated slots"] = joined(sorted(record.templated))
    fields[f"{key} | editorial flags"] = joined(sorted(set(record.flags)))
    for slot in record.slots:
        fields[f"{key} | slot {slot.name} | claims"] = joined(slot.claims)
        fields[f"{key} | slot {slot.name} | versions"] = joined(sorted({citation.version for citation in slot.citations}))
    return fields


def build_fields(build: BuildRecord) -> dict[str, str]:
    return {name: value for record in build.journeys for name, value in journey_fields(record).items()}


def standing(earlier: tuple[str, ...], later: tuple[str, ...]) -> Standing:
    if len(set(earlier)) > 1 or len(set(later)) > 1:
        return "unsettled"
    if earlier[0] == later[0]:
        return "stable"
    return "moved"


def side_by_side(earlier: tuple[BuildRecord, ...], later: tuple[BuildRecord, ...]) -> tuple[FieldStanding, ...]:
    """Each deciding field across two evals' builds: stable when both evals held one value and it is the same, moved
    when each held one value and they differ, and unsettled when either eval varied within itself."""
    assert earlier and later, "two evals with builds to set beside each other"
    before = [build_fields(build) for build in earlier]
    after = [build_fields(build) for build in later]
    names = sorted({name for fields in (*before, *after) for name in fields})
    rows = []
    for name in names:
        earlier_values = tuple(fields.get(name, ABSENT) for fields in before)
        later_values = tuple(fields.get(name, ABSENT) for fields in after)
        rows.append(FieldStanding(field=name, earlier=earlier_values, later=later_values, standing=standing(earlier_values, later_values)))
    return tuple(rows)
