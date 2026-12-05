"""S1 to S3: what the shown excerpts cite and which versions a plan uses, by policy class (section 10, "Sources").
"""

from __future__ import annotations

from curator.domain.contracts import ArtifactVersion, GateResult
from curator.domain.evidence_text import excerpt_sides, excerpt_text, ref_resolves, sha256_of, version_intact
from curator.domain.gates.context import GateContext, verdict
from curator.domain.plan_reading import all_refs, exhibit_versions, quote_for, shown_excerpts


def shown_lines(context: GateContext) -> set[tuple[str, int]]:
    return {
        (side.blob_version, line)
        for excerpt in shown_excerpts(context.plan, context.evidence)
        for side in excerpt_sides(excerpt)
        for start, end in side.kept
        for line in range(start, end + 1)
    }


def cites_shown(context: GateContext) -> list[str]:
    shown = shown_lines(context)
    plan = context.plan
    cites = [ref for beat in plan.beats for ref in beat.cites]
    cites.extend(ref for decision in plan.decisions for option in decision.options for ref in option.cites)
    return [
        f"a citation of lines {ref.start}-{ref.end} points outside the shown code"
        for ref in cites
        if any((ref.version_id, line) not in shown for line in range(ref.start, ref.end + 1))
    ]


def excerpt_problems(context: GateContext) -> list[str]:
    problems = []
    for exhibit in context.plan.exhibits:
        if exhibit.kind in ("code", "view") and context.evidence.excerpt(exhibit.ref) is None:
            problems.append(f"{exhibit.id} shows the unknown excerpt {exhibit.ref}")
        if exhibit.kind == "quote" and quote_for(context.plan, exhibit) is None:
            problems.append(f"{exhibit.id} shows a quote the plan does not hold")
    for excerpt in shown_excerpts(context.plan, context.evidence):
        for side in excerpt_sides(excerpt):
            version = context.evidence.episode.version(side.blob_version)
            if version is None or not version_intact(context.evidence, version):
                problems.append(f"{excerpt.path} at {side.revision[:8]} has no intact stored blob")
                continue
            text = excerpt_text(context.evidence, side)
            if text is None or sha256_of(text) != side.sha256:
                problems.append(f"{excerpt.path} at {side.revision[:8]} does not hash to its recorded excerpt")
    return problems


def gate_s1(context: GateContext) -> GateResult:
    problems = [
        f"a span of {ref.version_id} does not resolve to stored bytes with its hash"
        for ref in all_refs(context.plan, context.evidence)
        if not ref_resolves(context.evidence, ref)
    ]
    problems.extend(excerpt_problems(context))
    problems.extend(cites_shown(context))
    return verdict("S1", problems)


def used_versions(context: GateContext) -> list[ArtifactVersion | None]:
    plan, evidence = context.plan, context.evidence
    found: list[ArtifactVersion | None] = [version for exhibit in plan.exhibits for version in exhibit_versions(plan, evidence, exhibit)]
    found.extend(evidence.episode.version(ref.version_id) for ref in all_refs(plan, evidence))
    for beat in plan.beats:
        if beat.event is not None:
            event = evidence.episode.event(beat.event)
            if event is not None:
                found.append(evidence.episode.version(event.subject))
    return found


def gate_s2(context: GateContext) -> GateResult:
    problems = []
    for version in used_versions(context):
        if version is None:
            problems.append("the plan reads a version the episode does not hold")
        elif not version.complete:
            problems.append(f"{version.kind} {version.native_id} was not read to its end")
    return verdict("S2", problems)


def gate_s3(context: GateContext) -> GateResult:
    plan, evidence, policy = context.plan, context.evidence, context.policy
    problems = []
    for exhibit in plan.exhibits:
        versions = exhibit_versions(plan, evidence, exhibit)
        for version in versions:
            if version is None:
                continue
            if exhibit.kind in ("code", "view"):
                if version.use != "excerpt":
                    problems.append(f"{version.native_id} may not be excerpted")
                if version.license not in policy.osi_licenses:
                    problems.append(f"{version.native_id} is under {version.license}, which is not an OSI licence")
            if exhibit.kind == "quote" and version.use != "quote":
                problems.append(f"{version.kind} {version.native_id} may not be quoted")
    return verdict("S3", problems)
