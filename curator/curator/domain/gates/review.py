"""V1 and V2: the evidence gates of a change its review corrected (section 10, "The revised family"). They hold the
review comment to the commit and the function the decision shows, and the revision to that function.
"""

from __future__ import annotations

from curator.domain.contracts import Cut, Evidence, GateResult, Objection
from curator.domain.evidence_text import blob_version, version_text
from curator.domain.gates.context import GateContext, correcting_cut_of, discriminating, lines_in, upstream_observation, verdict
from curator.domain.observed import executed
from curator.domain.offers import participant
from curator.domain.plan_reading import code_exhibits, plan_cut
from curator.domain.readers import reader_at, unit_at
from curator.domain.source_shape import Unit


def stored_text(evidence: Evidence, path: str, revision: str) -> str | None:
    version = blob_version(evidence.episode, path, revision)
    if version is None:
        return None
    return version_text(evidence, version)


def author_problems(evidence: Evidence, objection: Objection, cut: Cut) -> list[str]:
    comment = evidence.episode.version(objection.version)
    subject = evidence.episode.version(cut.subject)
    if comment is None or comment.kind != "review_comment" or subject is None:
        return ["the decision turns on no stored review comment"]
    if not participant(comment, subject.author):
        return ["the comment is by the pull request's author or a bot"]
    return []


def shown_line(context: GateContext, objection: Objection) -> bool:
    return any(
        excerpt.path == objection.path and excerpt.after.revision == objection.commit and objection.line in lines_in(excerpt.after.kept)
        for excerpt in code_exhibits(context.plan, context.evidence)
    )


def gate_v1(context: GateContext) -> GateResult:
    evidence = context.evidence
    objection, cut = evidence.episode.objection, plan_cut(context.plan, evidence)
    if objection is None or cut is None or cut.code is None:
        return verdict("V1", ["the plan's cut turns on no review comment"])
    problems = author_problems(evidence, objection, cut)
    event = evidence.episode.event(objection.event)
    if cut.code.reviewed != objection.commit:
        problems.append(f"the cut shows {cut.code.reviewed[:8]}, and the comment was written on {objection.commit[:8]}")
    if event is None or event.subject != objection.version or event.at != cut.boundary:
        problems.append("the cut's boundary is not the moment of the comment")
    if not shown_line(context, objection):
        problems.append(f"line {objection.line} of {objection.path}, which the comment points at, is not shown")
    problems.extend(f"{version_id} belongs to the review and is admitted" for version_id in objection.withheld if version_id in cut.admitted)
    return verdict("V1", problems)


def unit_text(source: str, unit: Unit) -> str:
    return "\n".join(source.splitlines()[unit.start - 1:unit.end])


def ran_unit(context: GateContext, objection: Objection, unit: Unit) -> bool:
    lines = set(unit.lines())
    for probe in discriminating(context):
        found = upstream_observation(context.evidence, probe.id, objection.commit)
        if found is not None and lines & executed(probe, found).get(objection.path, frozenset()):
            return True
    return False


def gate_v2(context: GateContext) -> GateResult:
    evidence = context.evidence
    objection, merged = evidence.episode.objection, correcting_cut_of(context.plan, evidence)
    if objection is None or merged is None or merged.code is None:
        return verdict("V2", ["the plan's cut turns on no review comment"])
    seen = stored_text(evidence, objection.path, objection.commit)
    after = stored_text(evidence, objection.path, merged.code.reviewed)
    if seen is None or after is None:
        return verdict("V2", [f"{objection.path} is not stored at both commits"])
    unit = unit_at(objection.path, seen, objection.line)
    if unit is None:
        return verdict("V2", ["the comment points at no function"])
    problems = []
    later = next((found for found in reader_at(objection.path).units(after) if found.name == unit.name), None)
    if later is not None and unit_text(after, later) == unit_text(seen, unit):
        problems.append(f"the merged version leaves {unit.name} as the reviewer saw it")
    if not ran_unit(context, objection, unit):
        problems.append(f"no discriminating test ran {unit.name} at the commit the reviewer saw")
    return verdict("V2", problems)
