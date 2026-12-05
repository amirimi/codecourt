"""The bar of `specs/curator-llm-concreteness.md`, checked from the run records and eval reports alone.

Repeatable reads the latest live eval on the current policy and prompts: every build complete on its first attempt,
and no difference in what code decides, which is each journey's outcome, its decisions' option roles and kept hunks,
and its beats. Differences in claims, cited versions, templated slots, gate results and editorial flags are left to
the report. The other lines read what `curator deliver` delivered and the build that wrote each challenge: three from
two repositories under one policy and one prompts hash, no templated response, no editorial flag, a replay of the build
that wrote the same files, its cost, and no cache miss whose prefix changed or that nothing explains.
"""

from __future__ import annotations

from curator.domain.cache import FAILING_CAUSES, cache_misses
from curator.domain.contracts import Frozen
from curator.domain.evals import EvalReport
from curator.domain.runs import CaseRecord, RunManifest

DELIVERED = 3
REPOSITORIES = 2
DECIDED_FIELDS = ("outcome", "decisions", "beats", "journey")


class BarLine(Frozen):
    measure: str
    met: bool
    detail: str


class DeliveredCase(Frozen):
    """A delivered challenge with the build that wrote it."""

    case: CaseRecord
    build: RunManifest


def decided(field: str) -> bool:
    """Whether a difference touches what code decides."""
    if field in DECIDED_FIELDS:
        return True
    if field.startswith("decision ") and field.endswith(" options"):
        return True
    return field.startswith("option ") and field.endswith(" kept hunks")


def measured(evals: tuple[EvalReport, ...], policy_sha256: str, prompts_sha256: str) -> EvalReport | None:
    current = [report for report in evals if report.inputs.live and report.inputs.policy_sha256 == policy_sha256 and report.inputs.prompts_sha256 == prompts_sha256]
    if not current:
        return None
    return max(current, key=lambda report: report.created_at)


def repeatable(report: EvalReport | None) -> BarLine:
    if report is None:
        return BarLine(measure="Repeatable", met=False, detail="no live eval ran on the current policy and prompts")
    late = [build.build for build in report.builds if build.state != "complete" or build.attempt != 1]
    if late:
        return BarLine(measure="Repeatable", met=False, detail=f"{report.id}: builds {late} did not complete on their first attempt")
    differing = sorted({difference.field for difference in report.comparison.differences if decided(difference.field)})
    if differing:
        return BarLine(measure="Repeatable", met=False, detail=f"{report.id}: the builds differ in {', '.join(differing)}")
    return BarLine(measure="Repeatable", met=True, detail=f"{report.id}: {len(report.builds)} builds agree on outcome, option roles, kept hunks and beats")


def delivered_cases(manifests: tuple[RunManifest, ...]) -> tuple[DeliveredCase, ...]:
    """Each challenge a delivery delivered, with the latest build that wrote it."""
    keys = dict.fromkeys(candidate.subject for manifest in manifests if manifest.command == "deliver" for candidate in manifest.candidates if candidate.outcome == "delivered")
    builds = sorted((manifest for manifest in manifests if manifest.command in ("build", "run")), key=lambda manifest: manifest.started_at)
    found = []
    for key in keys:
        for build in reversed(builds):
            case = next((case for case in build.cases if case.key == key), None)
            if case is not None:
                found.append(DeliveredCase(case=case, build=build))
                break
    return tuple(found)


def delivered_line(cases: tuple[DeliveredCase, ...]) -> BarLine:
    repositories = {found.build.profile for found in cases}
    hashes = {(found.build.policy_sha256, found.build.prompts_sha256) for found in cases}
    met = len(cases) >= DELIVERED and len(repositories) >= REPOSITORIES and len(hashes) == 1
    detail = f"{len(cases)} delivered from {len(repositories)} repositories under {len(hashes)} policy and prompts hashes"
    return BarLine(measure="Delivered", met=met, detail=detail)


def responses_line(cases: tuple[DeliveredCase, ...]) -> BarLine:
    templated = [f"{found.case.key}: {slot}" for found in cases for slot in found.case.templated if slot.endswith(".response")]
    return BarLine(measure="Responses", met=bool(cases) and not templated, detail="; ".join(templated) or f"no templated response in {len(cases)} delivered")


def flags_line(cases: tuple[DeliveredCase, ...]) -> BarLine:
    flagged = [f"{found.case.key}: {', '.join(found.case.flags)}" for found in cases if found.case.flags]
    return BarLine(measure="Editorial flags", met=bool(cases) and not flagged, detail="; ".join(flagged) or f"none open in {len(cases)} delivered")


def replayed(found: DeliveredCase, manifests: tuple[RunManifest, ...]) -> bool:
    for manifest in manifests:
        if manifest.command == "replay" and manifest.replays == found.build.id:
            again = next((case for case in manifest.cases if case.key == found.case.key), None)
            if again is not None and again.files == found.case.files:
                return True
    return False


def reproducible_line(cases: tuple[DeliveredCase, ...], manifests: tuple[RunManifest, ...]) -> BarLine:
    missing = [found.case.key for found in cases if not replayed(found, manifests)]
    detail = f"no byte-for-byte replay of {', '.join(missing)}"
    if not missing:
        detail = f"{len(cases)} delivered rebuild byte for byte from the store alone"
    return BarLine(measure="Reproducible", met=bool(cases) and not missing, detail=detail)


def cost_line(report: EvalReport | None, cases: tuple[DeliveredCase, ...]) -> BarLine:
    parts = []
    if report is not None:
        parts += [f"{report.id} build {build.build}: {build.spent_usd:.4f}" for build in report.builds]
    for found in cases:
        share = found.build.spent_usd / len(found.build.cases)
        parts.append(f"{found.case.key}: {share:.4f} of build {found.build.id} at {found.build.spent_usd:.4f}")
    return BarLine(measure="Cost", met=report is not None and bool(cases), detail="; ".join(parts) or "nothing recorded")


def cache_line(report: EvalReport | None, cases: tuple[DeliveredCase, ...]) -> BarLine:
    misses = []
    if report is not None:
        misses += [(f"{report.id} build {build.build}", miss.cause) for build in report.builds for miss in build.misses]
    for found in {found.build.id: found for found in cases}.values():
        misses += [(found.build.id, miss.cause) for miss in cache_misses(found.build.requests)]
    failing = [f"{where}: {cause}" for where, cause in misses if cause in FAILING_CAUSES]
    detail = "; ".join(failing) or f"{len(misses)} misses, none whose prefix changed or that nothing explains"
    return BarLine(measure="Cache", met=report is not None and not failing, detail=detail)


def bar(evals: tuple[EvalReport, ...], manifests: tuple[RunManifest, ...], policy_sha256: str, prompts_sha256: str) -> tuple[BarLine, ...]:
    """Every line of the bar, in the spec's order."""
    report = measured(evals, policy_sha256, prompts_sha256)
    cases = delivered_cases(manifests)
    return (
        repeatable(report),
        delivered_line(cases),
        responses_line(cases),
        flags_line(cases),
        reproducible_line(cases, manifests),
        cost_line(report, cases),
        cache_line(report, cases),
    )
