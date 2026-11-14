"""One seed through every stage: assemble the episode once, then for each family in dependency order cut, distil,
compose, render, run the probes against the rendered case alone, validate, evaluate, and write the pair only when
every family's journey passed. Nothing here names a family: cut subjects, cut rules, skeletons and gates are resolved
from the family records."""

from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from curator.domain.budget import Meter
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
    Observation,
    Probe,
    QualitySignals,
    Seed,
    Unrendered,
    Usage,
    version_id,
)
from curator.domain.distil import CodeInputs, compared_revisions, distil
from curator.domain.evidence_text import text_key
from curator.domain.families import FamilyRegistry
from curator.domain.observed import target_path
from curator.domain.outcome import Abstain
from curator.domain.plan import SKELETONS
from curator.domain.policy import Policy, enablement
from curator.domain.profile import Profile
from curator.services.assemble import assemble, derive_outcomes, pull_revisions
from curator.services.briefs import Material
from curator.services.compose import Composer, material_claims, plan
from curator.services.cuts import cut, gather_code
from curator.services.evaluate import editorial_read, signals
from curator.services.observe import PackageFiles
from curator.services.ports import CaseAdapter, GitObjects, Model, ProbeRun, Sandbox, SourceReader, Store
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
    horizon: date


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


@dataclass
class BuildReport:
    seed: str
    journeys: list[Journey] = field(default_factory=list)
    stopped: Abstain | None = None
    written: str | None = None
    usage: Usage | None = None

    @property
    def passed(self) -> bool:
        return self.stopped is None and bool(self.journeys) and all(journey.stopped is None and journey.unrendered is None for journey in self.journeys)


def introducing_pull(episode: Episode, seed: Seed) -> int | None:
    if episode.attribution is None:
        return None
    return episode.attribution.pull


def correcting_pull(episode: Episode, seed: Seed) -> int | None:
    return seed.pull


CUT_SUBJECTS: dict[str, Callable[[Episode, Seed], int | None]] = {
    "introducing_change": introducing_pull,
    "correcting_change": correcting_pull,
}


def in_dependency_order(registry: FamilyRegistry) -> tuple[FamilySpec, ...]:
    """Each family after the family it requires."""
    ordered: list[FamilySpec] = []
    pending = list(registry.families.values())
    while pending:
        ready = [family for family in pending if family.requires is None or family.requires in {done.key for done in ordered}]
        assert ready, "the family registry holds a cycle"
        ordered.extend(ready)
        pending = [family for family in pending if family not in ready]
    return tuple(ordered)


def episode_texts(episode: Episode, store: Store) -> dict[str, str]:
    """The stored text of every version, keyed as the gates and the stages look it up."""
    texts: dict[str, str] = {}
    for version in episode.versions:
        key = text_key(version)
        if key is None or key in texts or not store.has_object(key):
            continue
        texts[key] = store.get_object(key).decode(errors="replace")
    return texts


def cut_family(pipeline: Pipeline, episode: Episode, seed: Seed, family: FamilySpec, prerequisite: Cut | None, tier: SecondTier | None) -> tuple[Episode, Cut | Abstain]:
    """The family's cut, with blob versions recorded first for every revision the cut may compare."""
    subject = CUT_SUBJECTS.get(family.cut_rule)
    assert subject is not None, f"no cut subject is named {family.cut_rule}"
    number = subject(episode, seed)
    if number is None:
        return episode, Abstain(reason="fix_without_introducer", stage="cut", detail=f"{family.key} has no pull request to cut")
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
    return episode, cut(episode, family, found.pull, prerequisite, pipeline.git, pipeline.adapter.capacity(), pipeline.profile)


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
        fetched_at=datetime.now(UTC),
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
    return episode.model_copy(update={"versions": (*episode.versions, *added)})


def material_for(pipeline: Pipeline, episode: Episode, record: Cut, family: FamilySpec, texts: dict[str, str], code: CodeInputs) -> Material | Abstain:
    assert record.code is not None, "a cut that shows code compares revisions"
    excerpts = distil(episode, record, pipeline.adapter.capacity(), code, compared_revisions(record, episode.cuts))
    if isinstance(excerpts, Abstain):
        return excerpts
    tests = {path: code.blob(path, record.code.reviewed) or "" for path in code.tests}
    return Material(episode=episode, cut=record, family=family, excerpts=excerpts, texts={**texts, **excerpts.texts}, tests=tests, project=pipeline.profile.project)


def claims_of(material: Material) -> tuple[Claim, ...]:
    rule = SKELETONS.get(material.family.skeleton)
    assert rule is not None, f"no skeleton is named {material.family.skeleton}"
    skeleton = rule(material.episode, material.cut, material.family, material.excerpts)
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


def bundle_of(journey: Journey, family: FamilySpec, pipeline: Pipeline, usage: Usage) -> Bundle:
    assert journey.composition is not None and journey.evidence is not None and journey.draft is not None and journey.quality is not None
    episode = journey.evidence.episode
    return Bundle(
        rulebook=pipeline.policy.rulebook,
        family=family.key,
        case=journey.draft.key,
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


def build_journey(pipeline: Pipeline, episode: Episode, family: FamilySpec, record: Cut, codes: dict[str, CodeInputs], composer: Composer, passed: frozenset[str]) -> Journey:
    journey = Journey(family=family.key, cut=record)
    texts = episode_texts(episode, pipeline.store)
    material = material_for(pipeline, episode, record, family, texts, codes[record.id])
    if isinstance(material, Abstain):
        journey.stopped = material
        return journey
    composed = plan(material, composer)
    if isinstance(composed, Abstain):
        journey.stopped = composed
        return journey
    journey.composition = composed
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
        journey.flags, _ = editorial_read(composed.plan, journey.evidence, pipeline.model)
    return journey


def build(pipeline: Pipeline, seed: Seed, meter: Meter, composer: Composer, tree: Path | None) -> BuildReport:
    """The seed's journeys. With a tree, a pair whose every journey passed is written into it."""
    report = BuildReport(seed=seed.id)
    families = in_dependency_order(pipeline.registry)
    for family in families:
        stopped = enablement(pipeline.policy, family.key)
        if stopped is not None:
            report.stopped = stopped
            return report
    assembled = assemble(seed, families[0], pipeline.store, pipeline.sandbox, pipeline.sources, pipeline.git, pipeline.profile, pipeline.policy, meter, pipeline.suite)
    if isinstance(assembled, Abstain):
        report.stopped = assembled
        return report
    episode = assembled
    tier = second_tier(pipeline.suite, pipeline.git, pipeline.profile, pipeline.policy, meter)
    cuts: dict[str, Cut] = {}
    for family in families:
        prerequisite = None
        if family.requires is not None:
            prerequisite = cuts.get(family.requires)
            if prerequisite is None:
                report.stopped = Abstain(reason="E9", stage="cut", detail=f"{family.key} requires a cut of {family.requires}")
                return report
        episode, record = cut_family(pipeline, episode, seed, family, prerequisite, tier)
        if isinstance(record, Abstain):
            report.stopped = record
            return report
        cuts[family.key] = record
    episode = episode.model_copy(update={"cuts": tuple(cuts.values())})
    episode = episode.model_copy(update={"outcomes": derive_outcomes(episode, episode.cuts)})
    codes: dict[str, CodeInputs] = {}
    for record in episode.cuts:
        assert record.code is not None, "a cut that shows code compares revisions"
        codes[record.id] = gather_code(pipeline.git, record.code, compared_revisions(record, episode.cuts) or (), pipeline.profile)
        episode = code_versions(pipeline, episode, record.code, codes[record.id])
    passed: set[str] = set()
    for family in families:
        if family.requires is not None and cuts[family.requires].id not in passed:
            report.journeys.append(Journey(family=family.key, cut=cuts[family.key], stopped=Abstain(reason="E9", stage="compose", detail=f"the {family.requires} journey it follows did not pass, so nothing is composed")))
            continue
        journey = build_journey(pipeline, episode, family, cuts[family.key], codes, composer, frozenset(passed))
        report.journeys.append(journey)
        if journey.stopped is None and journey.unrendered is None:
            passed.add(cuts[family.key].id)
    report.usage = meter.usage()
    if tree is not None and report.passed:
        deliver_into(pipeline, report, families, tree)
    return report


def drafted_cases(pipeline: Pipeline, report: BuildReport, families: tuple[FamilySpec, ...]) -> tuple[tuple[CaseDraft, Bundle], ...]:
    assert report.usage is not None
    return tuple((journey.draft, bundle_of(journey, family, pipeline, report.usage)) for journey, family in zip(report.journeys, families, strict=True) if journey.draft is not None)


def adapter_gates(pipeline: Pipeline, report: BuildReport, families: tuple[FamilySpec, ...], tree: Path) -> tuple[GateResult, ...]:
    """L1 and L2: the drafts written into a scratch copy of the tree, checked by the application itself."""
    with tempfile.TemporaryDirectory() as scratch:
        trial = Path(scratch) / "tree"
        shutil.copytree(tree, trial)
        write(drafted_cases(pipeline, report, families), trial, pipeline.profile)
        return pipeline.adapter.check(trial)


def deliver_into(pipeline: Pipeline, report: BuildReport, families: tuple[FamilySpec, ...], tree: Path) -> None:
    """Writes the pair into the tree only when the application accepts it, recording L1 and L2 on each journey."""
    checks = adapter_gates(pipeline, report, families, tree)
    stopped = first_failure(checks)
    for journey in report.journeys:
        journey.gates = (*journey.gates, *checks)
        journey.stopped = stopped
    if stopped is None:
        report.written = write(drafted_cases(pipeline, report, families), tree, pipeline.profile)
