"""One seed through every stage. The episode is assembled once from the seed's finding. For each enabled family the
finding's trajectory seeds, the journey's cut is made on the change that began the behaviour, and the consequence's cut,
when the family names one, is recorded beside it for the evidence gates. The journey is then distilled, composed, rendered, run against the rendered case alone, validated and
evaluated. Every journey that passed is written. Nothing here names a family: cut rules, skeletons and gates are
resolved from the family records."""

from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from curator.adapters.github_payloads import ApiReviewComment
from curator.domain.budget import BudgetExhausted, Meter
from curator.domain.consequence import Finding
from curator.domain.contracts import (
    ArtifactVersion,
    AvailabilityBasis,
    Bundle,
    CaseDraft,
    CatalogueEntry,
    Claim,
    CodeRevisions,
    Composition,
    Cut,
    EditorialFlag,
    Episode,
    Evidence,
    Excerpt,
    FamilySpec,
    GateResult,
    JourneyPlan,
    Observation,
    Probe,
    QualitySignals,
    Seed,
    Unrendered,
    Usage,
    version_id,
)
from curator.domain.change_hunks import shown_change
from curator.domain.distil import CodeInputs, compared_revisions, distil
from curator.domain.evidence_text import text_key
from curator.domain.families import FamilyRegistry
from curator.domain.gates.catalogue import catalogued
from curator.domain.observed import target_path, unrepeated
from curator.domain.offers import Anchor
from curator.domain.outcome import Abstain
from curator.domain.plan import SKELETONS
from curator.domain.policy import Policy, enablement
from curator.domain.profile import Profile
from curator.services.assemble import assemble, derive_outcomes, pull_revisions
from curator.services.briefs import Material
from curator.services.compose.plan import material_claims, plan
from curator.services.compose.session import Composer
from curator.services.cuts import cut, gather_code
from curator.services.evaluate import editorial_read, signals
from curator.services.observe import PackageFiles
from curator.services.ports import CaseAdapter, GitObjects, Model, ModelFailed, ProbeRun, Sandbox, SourceReader, Store
from curator.services.validate import first_failure, validate
from curator.services.tests_tier import SecondTier, SuiteTools, observe_probes, second_tier
from curator.services.write import write


@dataclass(frozen=True)
class Pipeline:
    """The adapters one build runs on."""

    store: Store
    sources: SourceReader
    git: GitObjects
    sandbox: Sandbox
    suite: SuiteTools | None
    model: Model
    adapter: CaseAdapter
    registry: FamilyRegistry
    policy: Policy
    profile: Profile
    catalogue: Callable[[], tuple[CatalogueEntry, ...]]
    closed: frozenset[str]
    clock: Callable[[], datetime]


@dataclass
class Journey:
    """One family's journey as far as it got."""

    family: str
    cut: Cut | None = None
    composition: Composition | None = None
    evidence: Evidence | None = None
    draft: CaseDraft | None = None
    gates: tuple[GateResult, ...] = ()
    quality: QualitySignals | None = None
    flags: tuple[EditorialFlag, ...] = ()
    stopped: Abstain | None = None
    unrendered: Unrendered | None = None

    @property
    def passed(self) -> bool:
        return self.stopped is None and self.unrendered is None and self.draft is not None


@dataclass
class BuildReport:
    seed: str
    function: str
    journeys: list[Journey] = field(default_factory=list)
    stopped: Abstain | None = None
    written: str | None = None
    usage: Usage | None = None

    @property
    def passed(self) -> bool:
        return self.stopped is None and bool(self.delivered())

    def delivered(self) -> list[Journey]:
        return [journey for journey in self.journeys if journey.passed]


def episode_texts(episode: Episode, store: Store) -> dict[str, str]:
    """The stored text of every version, keyed as the gates and the stages look it up."""
    texts: dict[str, str] = {}
    for version in episode.versions:
        key = text_key(version)
        if key is None or key in texts or not store.has_object(key):
            continue
        texts[key] = store.get_object(key).decode(errors="replace")
    return texts


def cut_on(pipeline: Pipeline, episode: Episode, family: FamilySpec, rule: str, number: int, prerequisite: Cut | None, tier: SecondTier | None) -> tuple[Episode, Cut | Abstain]:
    """A rule's cut on one pull request, with blob versions recorded first for every revision the cut may compare."""
    found = pipeline.sources.pull(pipeline.profile.repository, number)
    if found.pull is None:
        return episode, Abstain(reason="source_gap", stage="cut", detail=f"pull request {number} is {found.status}")
    revisions = pull_revisions(pipeline.git, found.pull)
    if isinstance(revisions, Abstain):
        return episode, revisions
    teaching = revisions.base
    if prerequisite is not None and prerequisite.code is not None:
        teaching = prerequisite.code.reviewed
    candidate = CodeRevisions(reviewed=revisions.head, base=revisions.base, teaching_base=teaching)
    episode = observed_at(pipeline, episode, (candidate.base, candidate.teaching_base, candidate.reviewed), tier)
    episode = code_versions(pipeline, episode, candidate, gather_code(pipeline.git, candidate, (), pipeline.profile))
    return episode, cut(episode, family, rule, found.pull, prerequisite, pipeline.git, pipeline.adapter.capacity(), pipeline.profile)


def observed_at(pipeline: Pipeline, episode: Episode, revisions: tuple[str, ...], tier: SecondTier | None) -> Episode:
    """The episode with every probe observed at each revision a cut may compare, where it was not observed yet."""
    seen = {observation.revision for observation in episode.observations}
    missing = tuple(sorted({revision for revision in revisions if revision not in seen}))
    if not missing or not episode.probes:
        return episode
    files = PackageFiles(git=pipeline.git, roots=pipeline.profile.package_roots)
    found = observe_probes(episode.probes, missing, pipeline.sandbox, files, tier)
    return episode.model_copy(update={"observations": (*episode.observations, *found)})


def commit_availability(pipeline: Pipeline, episode: Episode, revisions: tuple[str, ...]) -> tuple[datetime | None, tuple[str, ...]]:
    """The earliest moment any of these commits is proven to exist, from the episode or the versions the collector
    recorded. An ancestor is available by the same moment."""
    recorded = [version for revision in revisions for version in pipeline.store.versions(pipeline.profile.repository, "commit", revision)]
    known = [version for version in (*episode.versions, *recorded) if version.kind == "commit" and version.native_id in revisions and version.available_by is not None]
    if not known:
        return None, ()
    earliest = min(known, key=lambda version: version.available_by or datetime.max.replace(tzinfo=UTC))
    return earliest.available_by, (earliest.id,)


def blob_record(pipeline: Pipeline, path: str, revision: str, data: bytes, available: tuple[datetime | None, tuple[str, ...]]) -> ArtifactVersion:
    repository = pipeline.profile.repository
    sha256 = pipeline.store.put_object(data)
    native = f"{path}@{revision}"
    available_by, refs = available
    basis: AvailabilityBasis = "unknown"
    if available_by is not None:
        basis = "git_object_at_event"
    return ArtifactVersion(
        id=version_id("git", repository, "blob", native, sha256),
        provider="git",
        repository=repository,
        kind="blob",
        native_id=native,
        version_key=sha256,
        url=f"https://github.com/{repository}/blob/{revision}/{path}",
        author=None,
        agent="none",
        object_sha256=sha256,
        text_sha256=None,
        created_at=None,
        edited_at=None,
        fetched_at=pipeline.clock(),
        available_by=available_by,
        availability_basis=basis,
        availability_refs=refs,
        complete=True,
        use=pipeline.policy.use["repository_code"],
        license=pipeline.profile.license,
    )


def code_versions(pipeline: Pipeline, episode: Episode, compared: CodeRevisions, code: CodeInputs) -> Episode:
    """The episode with a blob version for every file a cut shows or the harness read at the revisions it compares.
    A blob is available when the reviewed commit is, because every compared revision is its ancestor or itself."""
    revisions = (compared.base, compared.teaching_base, compared.reviewed)
    available = commit_availability(pipeline, episode, (compared.reviewed,))
    paths = set(code.changed)
    for observation in episode.observations:
        if observation.revision in revisions:
            paths.update(observation.used)
    known = {version.native_id for version in episode.versions if version.kind == "blob"}
    added: list[ArtifactVersion] = []
    for path in sorted(paths):
        for revision in sorted(set(revisions)):
            if f"{path}@{revision}" in known:
                continue
            data = pipeline.git.blob(revision, path)
            if data is None:
                continue
            version = blob_record(pipeline, path, revision, data, available)
            pipeline.store.record_version(version)
            added.append(version)
    return origin_versions(pipeline, episode.model_copy(update={"versions": (*episode.versions, *added)}))


def origin_versions(pipeline: Pipeline, episode: Episode) -> Episode:
    """The episode with the blob each test probe's origin names: its test file at the change whose tests laid it over
    the revision. The table makes those probes, and an observation claim about one cites its test's lines."""
    held = {version.id for version in episode.versions}
    added: list[ArtifactVersion] = []
    for probe in episode.probes:
        if probe.tier != "tests" or probe.origin_ref is None or probe.overlay is None or probe.origin_ref.version_id in held:
            continue
        path = probe.target.split("::", 1)[0]
        data = pipeline.git.blob(probe.overlay.revision, path)
        assert data is not None, f"the test file {path} of {probe.id} is missing at {probe.overlay.revision}"
        version = blob_record(pipeline, path, probe.overlay.revision, data, (None, ()))
        assert version.id == probe.origin_ref.version_id, f"the origin of {probe.id} names {probe.origin_ref.version_id}, not the blob {version.id}"
        pipeline.store.record_version(version)
        held.add(version.id)
        added.append(version)
    return episode.model_copy(update={"versions": (*episode.versions, *added)})


@dataclass(frozen=True)
class SandboxPartials:
    """Runs probes on a partial version of the change: harness probes on the revision's package files with the partial
    files in their place, and test probes with the partial files laid over the revision beside their own tests."""

    sandbox: Sandbox
    files: PackageFiles
    tier: SecondTier | None

    def observe(self, probes: tuple[Probe, ...], revision: str, texts: dict[str, str], label: str) -> tuple[Observation, ...]:
        found: list[Observation] = []
        harness = tuple(probe for probe in probes if probe.tier == "harness")
        tests = tuple(probe for probe in probes if probe.tier == "tests")
        if harness:
            targets = tuple(sorted({target_path(probe) for probe in harness} | set(texts)))
            mapping = {**self.files.files(revision, targets), **{path: text.encode() for path, text in texts.items()}}
            found.extend(self.sandbox.observe(ProbeRun(revision=label, files=mapping, probes=harness)))
        if tests and self.tier is not None:
            found.extend(self.tier.observe_overlaid(tests, revision, {path: text.encode() for path, text in texts.items()}, label))
        return tuple(found)


def material_for(pipeline: Pipeline, episode: Episode, record: Cut, family: FamilySpec, texts: dict[str, str], code: CodeInputs) -> Material | Abstain:
    assert record.code is not None, "a cut that shows code compares revisions"
    excerpts = distil(episode, record, pipeline.adapter.capacity(), code, compared_revisions(record, episode.cuts))
    if isinstance(excerpts, Abstain):
        return excerpts
    tests = {path: code.blob(path, record.code.reviewed) or "" for path in code.tests}
    hunks, bases = shown_change(code, record.code, excerpts)
    return Material(episode=episode, cut=record, family=family, excerpts=excerpts, texts={**texts, **excerpts.texts}, tests=tests, project=pipeline.profile.project, hunks=hunks, bases=bases, anchors=remark_anchors(pipeline.store, episode))


def remark_anchors(store: Store, episode: Episode) -> dict[str, Anchor]:
    """Where each review comment of the episode sits in its change, read from the page it was stored from."""
    anchors: dict[str, Anchor] = {}
    for version in episode.versions:
        if version.kind != "review_comment":
            continue
        page = json.loads(store.get_object(version.object_sha256))
        items = page
        if isinstance(page, dict):
            items = [page]
        for item in items:
            comment = ApiReviewComment.model_validate(item)
            if str(comment.id) == version.native_id:
                anchors[version.id] = Anchor(path=comment.path, line=comment.line)
    return anchors


def claims_of(material: Material) -> tuple[Claim, ...]:
    rule = SKELETONS.get(material.family.skeleton)
    assert rule is not None, f"no skeleton is named {material.family.skeleton}"
    skeleton = rule(material.episode, material.cut, material.family, material.excerpts, material.texts)
    assert not isinstance(skeleton, Abstain), "the skeleton that composed the plan builds again"
    return material_claims(material, skeleton)


def target_excerpt(excerpts: tuple[Excerpt, ...], probe: Probe) -> Excerpt | None:
    path = target_path(probe)
    return next((excerpt for excerpt in excerpts if excerpt.kind == "change" and excerpt.path == path), None)


def excerpt_observations(draft: CaseDraft, excerpts: tuple[Excerpt, ...], probes: tuple[Probe, ...], sandbox: Sandbox) -> tuple[Observation, ...]:
    """The probes against exactly the files the case holds for each side, as its evidence/check.py will run them."""
    files = {item.path: item.text for item in draft.files}
    document = files.get("evidence/probes.json")
    if document is None:
        return ()
    recorded = json.loads(document)
    if recorded["tier"] != "harness":
        return ()
    shown = {entry["id"] for entry in recorded["probes"]}
    batch = tuple(probe for probe in probes if probe.id in shown)
    if not batch:
        return ()
    target = target_excerpt(excerpts, batch[0])
    assert target is not None, "the probes target a shown file"
    found: list[Observation] = []
    for side_name, side in recorded["sides"].items():
        revision_side = target.after
        if side_name == "before":
            assert target.before is not None, "a change has a before side"
            revision_side = target.before
        mapping = {upstream: files[local].encode() for upstream, local in side["files"].items()}
        found.extend(sandbox.observe(ProbeRun(revision=f"excerpt:{revision_side.sha256}", files=mapping, probes=batch)))
    return tuple(found)


def bundle_of(journey: Journey, family: FamilySpec, pipeline: Pipeline, usage: Usage, function: str) -> Bundle:
    assert journey.composition is not None and journey.evidence is not None and journey.draft is not None and journey.quality is not None
    episode = journey.evidence.episode
    return Bundle(
        rulebook=pipeline.policy.rulebook,
        family=family.key,
        case=journey.draft.key,
        function=function,
        revision=1,
        plan=journey.composition.plan,
        adapter=f"{pipeline.adapter.name}@1",
        cuts=episode.cuts,
        versions=episode.versions,
        excerpts=journey.evidence.excerpts,
        relationships=episode.relationships,
        events=episode.events,
        probes=episode.probes,
        observations=(*episode.observations, *journey.evidence.excerpt_observations),
        attribution=episode.attribution,
        claims=journey.evidence.claims,
        gates=journey.gates,
        review=journey.composition.findings,
        quality=journey.quality,
        flags=journey.flags,
        usage=usage,
        model=pipeline.policy.model.id,
        horizon=episode.horizon,
    )


def read_as_editor(pipeline: Pipeline, journey: Journey, plan: JourneyPlan, evidence: Evidence) -> None:
    """The editorial flags of a journey whose gates passed. A read that failed stops the journey, because its flags are
    unknown, and the next run replays every other reply and asks for this one alone."""
    try:
        journey.flags, _ = editorial_read(plan, evidence, pipeline.model)
    except ModelFailed as failed:
        journey.stopped = Abstain(reason="editorial_unread", stage="editorial", detail=str(failed))


def build_journey(pipeline: Pipeline, episode: Episode, family: FamilySpec, record: Cut, codes: dict[str, CodeInputs], composer: Composer, passed: frozenset[str]) -> Journey:
    journey = Journey(family=family.key, cut=record)
    texts = episode_texts(episode, pipeline.store)
    material = material_for(pipeline, episode, record, family, texts, codes[record.id])
    if isinstance(material, Abstain):
        journey.stopped = material
        return journey
    published = catalogued(Evidence(episode=episode, excerpts=material.excerpts.excerpts, excerpt_observations=(), claims=(), texts=material.texts), record, material.excerpts.changes(), pipeline.catalogue())
    if published:
        journey.stopped = Abstain(reason="K1", stage="compose", detail=f"{'; '.join(published)}, so nothing is composed")
        return journey
    unsettled = unrepeated(episode, pipeline.policy.sandbox.repeats)
    if unsettled:
        journey.stopped = Abstain(reason="E2", stage="compose", detail=f"{unsettled[0].id} agreed in {unsettled[0].repeats} runs, fewer than {pipeline.policy.sandbox.repeats}, so nothing is composed")
        return journey
    composed = plan(material, composer)
    if isinstance(composed, Abstain):
        journey.stopped = composed
        return journey
    journey.composition = composed
    if composed.narrower is not None:
        episode = episode.model_copy(update={"observations": (*episode.observations, *composed.narrowed), "narrower": composed.narrower})
        material = material.model_copy(update={"episode": episode})
    evidence = Evidence(episode=episode, excerpts=material.excerpts.excerpts, excerpt_observations=(), claims=claims_of(material), texts=material.texts)
    rendered = pipeline.adapter.render(composed.plan, evidence)
    if isinstance(rendered, Unrendered):
        journey.unrendered = rendered
        journey.evidence = evidence
        return journey
    alone = excerpt_observations(rendered, material.excerpts.excerpts, episode.probes, pipeline.sandbox)
    journey.evidence = evidence.model_copy(update={"excerpt_observations": alone})
    journey.draft = pipeline.adapter.render(composed.plan, journey.evidence)
    journey.gates = validate(composed, journey.evidence, family, pipeline.policy, pipeline.adapter.capacity(), pipeline.adapter.limits(), pipeline.catalogue(), passed)
    journey.stopped = first_failure(journey.gates)
    journey.quality = signals(composed.plan, journey.evidence)
    if journey.stopped is None:
        read_as_editor(pipeline, journey, composed.plan, journey.evidence)
    return journey


@dataclass
class Seeded:
    """One seed's episode as the build grows it: each family's journey cut, each cut's code, and the families an
    evidence builder stopped."""

    episode: Episode
    stopped: dict[str, Abstain]
    cuts: dict[str, Cut] = field(default_factory=dict)
    codes: dict[str, CodeInputs] = field(default_factory=dict)


def make_cut(pipeline: Pipeline, seeded: Seeded, seed: Seed, family: FamilySpec, tier: SecondTier | None) -> Abstain | None:
    """The journey's cut on the change that began the behaviour, then the consequence's cut when the family names a
    rule for it, which names the first as its prerequisite and is recorded for the evidence gates alone. Either may
    give why the journey has no cut."""
    found = seeded.stopped.get(family.key)
    if found is not None:
        return found
    attribution = seeded.episode.attribution
    if attribution is None or attribution.pull is None:
        return Abstain(reason="fix_without_introducer", stage="cut", detail="the cut commit belongs to no pull request")
    try:
        return cut_pair(pipeline, seeded, seed, family, tier, attribution.pull)
    except BudgetExhausted as spent:
        return Abstain(reason="budget_paused", stage="cut", detail=str(spent))


def cut_pair(pipeline: Pipeline, seeded: Seeded, seed: Seed, family: FamilySpec, tier: SecondTier | None, pull: int) -> Abstain | None:
    """The cut on `pull`, then the consequence's cut when the family names a rule for it, recorded on `seeded`."""
    episode, record = cut_on(pipeline, seeded.episode, family, family.cut_rule, pull, None, tier)
    seeded.episode = episode
    if isinstance(record, Abstain):
        return record
    cuts: tuple[Cut, ...] = (record,)
    if family.consequence_rule is not None:
        episode, consequence = cut_on(pipeline, seeded.episode, family, family.consequence_rule, seed.pull, record, tier)
        seeded.episode = episode
        if isinstance(consequence, Abstain):
            return consequence
        cuts = (record, consequence)
    seeded.cuts[family.key] = record
    seeded.episode = seeded.episode.model_copy(update={"cuts": cuts, "outcomes": derive_outcomes(seeded.episode, cuts)})
    return None


def code_for(pipeline: Pipeline, seeded: Seeded, record: Cut) -> CodeInputs:
    """The cut's code, read at its revisions and the revisions gate E7 compares, with blob versions recorded."""
    found = seeded.codes.get(record.id)
    if found is not None:
        return found
    assert record.code is not None, "a cut that shows code compares revisions"
    found = gather_code(pipeline.git, record.code, compared_revisions(record, seeded.episode.cuts) or (), pipeline.profile)
    seeded.episode = code_versions(pipeline, seeded.episode, record.code, found)
    seeded.codes[record.id] = found
    return found


def attempt(pipeline: Pipeline, seeded: Seeded, family: FamilySpec, cut_stop: Abstain | None, composer: Composer, passed: set[str]) -> Journey:
    """One family's journey, or why it stopped before composing."""
    if cut_stop is not None:
        return Journey(family=family.key, stopped=cut_stop)
    record = seeded.cuts[family.key]
    code_for(pipeline, seeded, record)
    journey = build_journey(pipeline, seeded.episode, family, record, seeded.codes, composer, frozenset(passed))
    if journey.passed:
        passed.add(record.id)
    return journey


def enabled_families(pipeline: Pipeline, finding: Finding) -> tuple[tuple[FamilySpec, ...], Abstain | None]:
    """The families the finding's trajectory seeds that `policy.yaml` enables, or the first refusal when none is."""
    families = pipeline.registry.seeded_by(finding.change.kind)
    assert families, f"no family is seeded by a change that {finding.change.kind}"
    enabled = tuple(family for family in families if enablement(pipeline.policy, family.key) is None)
    if enabled:
        return enabled, None
    return (), enablement(pipeline.policy, families[0].key)


def build(pipeline: Pipeline, seed: Seed, finding: Finding, meter: Meter, composer: Composer, tree: Path | None) -> BuildReport:
    """The seed's journeys, one per enabled family. With a tree, every journey that passed is written into it."""
    report = BuildReport(seed=seed.id, function=seed.function)
    families, refused = enabled_families(pipeline, finding)
    if refused is not None:
        report.stopped = refused
        return report
    assembled = assemble(seed, finding, families, pipeline.store, pipeline.sandbox, pipeline.sources, pipeline.git, pipeline.profile, pipeline.policy, meter, pipeline.suite)
    if isinstance(assembled, Abstain):
        report.stopped = assembled
        return report
    seeded = Seeded(episode=assembled.episode, stopped=dict(assembled.stopped))
    tier = second_tier(pipeline.suite, pipeline.git, pipeline.profile, pipeline.policy, meter)
    passed: set[str] = set()
    for family in families:
        journey = attempt(pipeline, seeded, family, make_cut(pipeline, seeded, seed, family, tier), composer, passed)
        report.journeys.append(journey)
        if journey.stopped is not None and journey.stopped.reason == "budget_paused":
            break
    report.usage = meter.usage()
    if tree is not None and report.passed:
        write_passed(pipeline, report, tree)
    return report


def family_of(pipeline: Pipeline, journey: Journey) -> FamilySpec:
    found = pipeline.registry.get(journey.family)
    assert found is not None, f"the journey names {journey.family}, which the registry does not hold"
    return found


def drafted_cases(pipeline: Pipeline, report: BuildReport) -> tuple[tuple[CaseDraft, Bundle], ...]:
    assert report.usage is not None
    found = []
    for journey in report.delivered():
        assert journey.draft is not None
        found.append((journey.draft, bundle_of(journey, family_of(pipeline, journey), pipeline, report.usage, report.function)))
    return tuple(found)


def adapter_gates(pipeline: Pipeline, report: BuildReport, tree: Path) -> tuple[GateResult, ...]:
    """L1 and L2: the drafts written into a scratch copy of the tree, checked by the application itself."""
    with tempfile.TemporaryDirectory() as scratch:
        trial = Path(scratch) / "tree"
        shutil.copytree(tree, trial)
        write(drafted_cases(pipeline, report), trial, pipeline.profile, pipeline.closed)
        return pipeline.adapter.check(trial)


def write_passed(pipeline: Pipeline, report: BuildReport, tree: Path) -> None:
    """Writes every journey that passed into the tree only when the application accepts them, recording L1 and L2 on
    each."""
    checks = adapter_gates(pipeline, report, tree)
    stopped = first_failure(checks)
    delivered = report.delivered()
    cases = drafted_cases(pipeline, report)
    for journey in delivered:
        journey.gates = (*journey.gates, *checks)
        journey.stopped = stopped
    if stopped is None:
        report.written = write(cases, tree, pipeline.profile, pipeline.closed)
