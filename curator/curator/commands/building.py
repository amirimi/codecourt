"""One function's build: its table, then a build for each behaviour change that was fixed or reverted, then for each that
held while the repository's catalogue has room for one.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from curator.adapters.licode_case import curated_families
from curator.adapters.model import RecordedModel
from curator.adapters.sandbox import RecordedSandbox, harness_sha256
from curator.commands.wiring import (
    Adapters,
    CommandStopped,
    meter_within,
    pipeline_over,
    policy_and_profile,
    recorded_model,
    suite_tools,
    table_builder,
)
from curator.domain.budget import BudgetExhausted
from curator.domain.consequence import Consequence, Finding, Held, NoConsequence, trajectories
from curator.domain.contracts import Seed
from curator.domain.families import REGISTRY
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.domain.selection import Remark, judgement, outlived, tally
from curator.domain.table import barren
from curator.services.assemble import owning_pull
from curator.services.build import Pipeline, SandboxPartials, build
from curator.services.compose.session import Composer, load_prompts
from curator.services.fetch import SourceDeferred
from curator.services.funnel import FunctionReport
from curator.services.lineage import lineages
from curator.services.observe import PackageFiles
from curator.services.report import report_lines
from curator.services.table import chain_text
from curator.services.tests_tier import SuiteTools, second_tier


def seeding_commits(finding: Finding) -> tuple[str, str | None]:
    """The commit whose pull request seeds the build, and the consequence: the fix or revert for a change a later one
    corrected, the change itself for one that held."""
    match finding.change:
        case Consequence():
            return finding.change.consequence, finding.change.consequence
        case Held():
            return finding.change.cut, None


def seed_for(pipeline: Pipeline, finding: Finding) -> Seed | None:
    """The seed of one behaviour change: the consequence's pull request, or the change's own when it held, or None
    when that commit belongs to none."""
    repository = pipeline.profile.repository
    commit, consequence = seeding_commits(finding)
    number = owning_pull(pipeline.sources, repository, commit)
    if number is None:
        return None
    found = pipeline.sources.pull(repository, number)
    if found.pull is None or found.pull.merged_at is None:
        return None
    return Seed(
        id=f"seed_{pipeline.profile.key}_{finding.change.cut[:12]}",
        profile=pipeline.profile.key,
        pull=number,
        title=found.pull.title,
        merged_at=found.pull.merged_at,
        priority=1.0,
        state="building",
        reason=None,
        function=finding.lineage.key,
        cut=finding.change.cut,
        consequence=consequence,
    )


def held_judgement(pipeline: Pipeline, seed: Seed, finding: Finding) -> str | None:
    """Why the held change's pull request carries a judgement worth testing, or None."""
    pull = pipeline.sources.pull(pipeline.profile.repository, seed.pull).pull
    assert pull is not None, "the seed's pull request was read when the seed was made"
    remarks = []
    for identifier in (*pull.reviews, *pull.review_comments, *pull.issue_comments):
        version = pipeline.sources.version(identifier)
        if version is not None:
            remarks.append(Remark(version=version, text=pipeline.sources.text(identifier) or ""))
    change = next((found for found in finding.lineage.changes if found.sha == finding.change.cut), None)
    return judgement(pull, tuple(remarks), change)


@dataclass(frozen=True)
class Building:
    """What every build of one function's changes shares."""

    adapters: Adapters
    policy: Policy
    profile: Profile
    model: RecordedModel
    sandbox: RecordedSandbox
    suite: SuiteTools
    tree: Path
    remaining: float


def held_last(result: Consequence | Held | NoConsequence) -> bool:
    return isinstance(result, Held)


def build_function(adapters: Adapters, profile_key: str, function: str, tree: Path, remaining: float, run_id: str) -> FunctionReport:
    """One function's table, then a build for each behaviour change that was fixed or reverted, then for each that
    held, while the repository's catalogue has room for one."""
    policy, profile = policy_and_profile(profile_key)
    store, git = adapters.store, adapters.git
    path, _, member = function.partition("::")
    found = next((item for item in lineages(git, profile, git.head(profile.default_branch), (path,)) if item.member == member), None)
    if found is None:
        raise CommandStopped(f"{function} has no lineage at the head of {profile.default_branch}")
    sandbox = RecordedSandbox(inner=adapters.inner, store=store, run_id=run_id, harness=harness_sha256(adapters.target.checkout.harness()))
    suite = suite_tools(store, run_id, policy, adapters.tests)
    building = Building(adapters=adapters, policy=policy, profile=profile, model=recorded_model(store, policy, run_id, adapters.live), sandbox=sandbox, suite=suite, tree=tree, remaining=remaining)
    table = table_builder(store, policy, profile, git, sandbox, suite, run_id, adapters.stopwatch).build(found, profile.window.since)
    report = FunctionReport(function=function, barren=barren(table))
    for result in sorted(trajectories(table, found, policy.lineage.chain), key=held_last):
        match result:
            case NoConsequence():
                report.trajectories.append(result.trajectory)
                report.note(result.cut, result.trajectory, f"{len(result.flipped_at_cut)} rows flipped")
            case Consequence():
                report.trajectories.append(result.kind)
                report.note(result.cut, result.kind, chain_text(result))
                build_change(building, report, Finding(lineage=found, table=table, change=result))
            case Held():
                report.trajectories.append(result.kind)
                report.note(result.cut, "held", f"{len(result.flipped_at_cut)} rows flipped")
                build_change(building, report, Finding(lineage=found, table=table, change=result))
    return report


def build_change(building: Building, report: FunctionReport, finding: Finding) -> None:
    """One change's build, unless the run's money is spent, its seed has no merged pull request, or it held without a
    judgement worth testing or room in the repository's catalogue."""
    cut = finding.change.cut
    left = building.remaining - report.cost()
    if left <= 0:
        report.note(cut, "budget_paused", "the run's model money is spent")
        return
    adapters, policy, profile = building.adapters, building.policy, building.profile
    meter = meter_within(policy, left, adapters.stopwatch)
    pipeline = pipeline_over(adapters.store, adapters.http, adapters.token, adapters.git, building.sandbox, building.suite, building.model, policy, profile, meter, building.tree, adapters.target, adapters.closed, adapters.now)
    seed = admitted_seed(pipeline, report, finding, building.tree)
    if seed is None:
        return
    partials = SandboxPartials(sandbox=pipeline.sandbox, files=PackageFiles(git=adapters.git, roots=profile.package_roots), tier=second_tier(building.suite, adapters.git, profile, policy, meter))
    composer = Composer(model=building.model, meter=meter, limits=pipeline.adapter.limits(), target=pipeline.adapter.name, prompts=load_prompts(), policy=policy, capacity=pipeline.adapter.capacity(), partials=partials)
    report.builds.append(build(pipeline, seed, finding, meter, composer, building.tree))


def admitted_seed(pipeline: Pipeline, report: FunctionReport, finding: Finding, tree: Path) -> Seed | None:
    """The change's seed, or None with the note why it builds nothing: its seed has no merged pull request, it held
    without a judgement worth testing or room in the catalogue, reading its pull request reached the episode's budget,
    or GitHub asked for a longer wait than the curator takes."""
    cut = finding.change.cut
    try:
        seed = seed_for(pipeline, finding)
        if seed is None:
            report.note(cut, "fix_without_introducer", "the seeding commit belongs to no merged pull request")
            return None
        if isinstance(finding.change, Held):
            refused = held_refusal(pipeline, seed, finding, tree)
            if refused is not None:
                report.note(cut, "held", refused)
                return None
            report.note(cut, "held", "seeded, since its pull request carries a judgement to test")
    except BudgetExhausted as spent:
        report.note(cut, "budget_paused", str(spent))
        return None
    except SourceDeferred as deferred:
        report.note(cut, "source_deferred", str(deferred))
        return None
    return seed


def held_refusal(pipeline: Pipeline, seed: Seed, finding: Finding, tree: Path) -> str | None:
    """Why a held change is not built, or None when a later change ran on it, its pull request carries a judgement, and
    the repository's catalogue has room for another held challenge."""
    if not outlived(finding.change.cut, finding.table.revisions):
        return "it is the newest change to the function, so nothing later has run on it"
    if held_judgement(pipeline, seed, finding) is None:
        return "no review, comment or rewritten assertion carries a judgement to test"
    families = tuple(found for key in curated_families(tree, pipeline.profile.repository) if (found := REGISTRY.get(key)) is not None)
    counted = tally(families)
    if not counted.room_for_held():
        return f"the catalogue holds {counted.held} held and {counted.corrected} fixed or reverted challenges from this repository"
    return None


def function_lines(report: FunctionReport) -> list[str]:
    lines = [report.function, *report.lines()]
    for build_report in report.builds:
        lines.extend(report_lines(build_report))
    ended = report.trace()
    return [*lines, f"ended at the {ended.stage}: {ended.reason}"]
