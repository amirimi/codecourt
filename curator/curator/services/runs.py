"""Run records: the fixture tree a run started from, the cases it wrote, its journeys, and the lines `curator status`
prints. The command line assembles a `RunManifest` from these and the store keeps it."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Literal

from curator.domain.cache import CacheMiss, cache_misses
from curator.domain.bar import BarLine
from curator.domain.contracts import Beat, Bundle, Evidence, EvidenceRef, JourneyPlan, Option, Sentence
from curator.domain.evidence_text import quote_text, span_text
from curator.domain.plan_reading import quote_for
from curator.domain.runs import (
    BeatRecord,
    CaseRecord,
    CitationRecord,
    DecisionRecord,
    GateRecord,
    JourneyRecord,
    ModelCall,
    OptionRecord,
    ReviewRecord,
    RunManifest,
    SlotRecord,
)
from curator.services.build import BuildReport, Journey
from curator.services.ports import Store

SKIPPED = "__pycache__"


def tree_files(root: Path) -> list[Path]:
    return [path for path in sorted(root.rglob("*")) if path.is_file() and SKIPPED not in path.parts]


def tree_snapshot(store: Store, tree: Path) -> str:
    """The tree's files as store objects, listed in one more object whose hash names the snapshot."""
    listing = {str(path.relative_to(tree)): store.put_object(path.read_bytes()) for path in tree_files(tree)}
    return store.put_object(json.dumps(listing, sort_keys=True).encode())


def restore_tree(store: Store, snapshot: str, root: Path) -> Path:
    listing = json.loads(store.get_object(snapshot))
    assert isinstance(listing, dict), f"the snapshot {snapshot} lists no files"
    for relative, sha256 in listing.items():
        assert ".." not in PurePosixPath(relative).parts, f"{relative} leaves the tree"
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(store.get_object(sha256))
    return root


def case_record(tree: Path, key: str) -> CaseRecord:
    folder = tree / "cases" / key
    files = {str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest() for path in tree_files(folder)}
    bundle = Bundle.model_validate_json((folder / "evidence" / "bundle.json").read_bytes())
    return CaseRecord(key=key, files=files, templated=bundle.plan.templated, flags=tuple(flag.flag for flag in bundle.flags))


def bar_line(line: BarLine) -> str:
    standing = "not met"
    if line.met:
        standing = "met"
    return f"{line.measure}\t{standing}\t{line.detail}"


def bar_lines(lines: tuple[BarLine, ...]) -> list[str]:
    return [bar_line(line) for line in lines]


def journey_reason(journey: Journey) -> str:
    if journey.stopped is not None:
        return f"{journey.stopped.reason} at {journey.stopped.stage}: {journey.stopped.detail}"
    if journey.unrendered is not None:
        return f"unrendered: {journey.unrendered.reason} ({journey.unrendered.detail})"
    failed = [gate.id for gate in journey.gates if not gate.passed]
    if failed:
        return f"gates failed: {', '.join(failed)}"
    return "every gate passed"


def citations(refs: Iterable[EvidenceRef]) -> tuple[CitationRecord, ...]:
    return tuple(sorted({CitationRecord(version=ref.version_id, start=ref.start, end=ref.end) for ref in refs}, key=lambda each: (each.version, each.start, each.end)))


def sentences_slot(name: str, sentences: tuple[Sentence, ...]) -> SlotRecord:
    claims = tuple(sorted({claim for sentence in sentences for claim in sentence.claims}))
    return SlotRecord(name=name, text=" ".join(sentence.rendered for sentence in sentences), sentences=len(sentences), claims=claims, citations=())


def text_slot(name: str, text: str) -> SlotRecord:
    return SlotRecord(name=name, text=text, sentences=1, claims=(), citations=())


def cites_slot(name: str, refs: tuple[EvidenceRef, ...]) -> SlotRecord:
    return SlotRecord(name=name, text="", sentences=0, claims=(), citations=citations(refs))


def quote_slot(name: str, ref: EvidenceRef, evidence: Evidence | None) -> SlotRecord:
    text = ""
    if evidence is not None:
        text = quote_text(span_text(evidence, ref) or "")
    return SlotRecord(name=name, text=text, sentences=1, claims=(), citations=citations((ref,)))


def beat_slots(plan: JourneyPlan, beat: Beat, evidence: Evidence | None) -> list[SlotRecord]:
    slots = [sentences_slot(f"{beat.id}.{slot}", sentences) for slot, sentences in sorted(beat.prose.items())]
    if beat.cites:
        slots.append(cites_slot(f"{beat.id}.cites", beat.cites))
    for exhibit_id in beat.exhibits:
        exhibit = plan.exhibit(exhibit_id)
        if exhibit is not None and exhibit.kind == "quote":
            ref = quote_for(plan, exhibit)
            assert ref is not None, f"the quote exhibit {exhibit.id} names a quote of the plan"
            slots.append(quote_slot(f"{beat.id}.quote", ref, evidence))
    return slots


def option_slots(option: Option) -> list[SlotRecord]:
    where = f"option:{option.role}"
    slots = [text_slot(f"{where}.label", option.label), text_slot(f"{where}.detail", option.detail), sentences_slot(f"{where}.response", option.response)]
    if option.cites:
        slots.append(cites_slot(f"{where}.cites", option.cites))
    if option.request:
        slots.append(text_slot(f"{where}.request", option.request))
    return slots


def plan_slots(plan: JourneyPlan, evidence: Evidence | None) -> tuple[SlotRecord, ...]:
    slots = [slot for beat in plan.beats for slot in beat_slots(plan, beat, evidence)]
    slots += [slot for decision in plan.decisions for option in decision.options for slot in option_slots(option)]
    if plan.payoff:
        slots.append(sentences_slot("payoff", plan.payoff))
    return tuple(slots)


def decision_records(plan: JourneyPlan) -> tuple[DecisionRecord, ...]:
    return tuple(
        DecisionRecord(cut=decision.cut, options=tuple(OptionRecord(role=option.role, hunks=tuple(sorted(option.hunks))) for option in decision.options))
        for decision in plan.decisions
    )


def stopped_stage(journey: Journey) -> str | None:
    if journey.stopped is None:
        return None
    return journey.stopped.stage


def stop_code(journey: Journey) -> str | None:
    """The code a journey stopped with, apart from its detail: the abstention's reason, or why it went unrendered."""
    if journey.stopped is not None:
        return journey.stopped.reason
    if journey.unrendered is not None:
        return f"unrendered:{journey.unrendered.reason}"
    return None


def journey_record(report: BuildReport, journey: Journey) -> JourneyRecord:
    """The journey's outcome, and every element a later build of the same seed is matched by, from its plan when it
    reached one."""
    outcome: Literal["written", "stopped"] = "stopped"
    if journey.passed and report.written is not None:
        outcome = "written"
    decisions: tuple[DecisionRecord, ...] = ()
    beats: tuple[BeatRecord, ...] = ()
    slots: tuple[SlotRecord, ...] = ()
    templated: tuple[str, ...] = ()
    review: tuple[ReviewRecord, ...] = ()
    if journey.composition is not None:
        plan = journey.composition.plan
        decisions = decision_records(plan)
        beats = tuple(BeatRecord(id=beat.id, phase=beat.phase, event=beat.event) for beat in plan.beats)
        slots = plan_slots(plan, journey.evidence)
        templated = plan.templated
        review = tuple(ReviewRecord(rule=finding.rule, verdict=finding.verdict) for finding in journey.composition.findings)
    return JourneyRecord(
        seed=report.seed,
        family=journey.family,
        outcome=outcome,
        reason=journey_reason(journey),
        stopped=stop_code(journey),
        stage=stopped_stage(journey),
        flags=tuple(flag.flag for flag in journey.flags),
        decisions=decisions,
        beats=beats,
        slots=slots,
        gates=tuple(GateRecord(id=gate.id, passed=gate.passed) for gate in journey.gates),
        templated=templated,
        review=review,
    )


def journey_records(report: BuildReport) -> tuple[JourneyRecord, ...]:
    return tuple(journey_record(report, journey) for journey in report.journeys)


def written_keys(reports: Iterable[BuildReport]) -> tuple[str, ...]:
    return tuple(journey.draft.key for report in reports if report.written is not None for journey in report.delivered() if journey.draft is not None)


def files_sha256(texts: Iterable[bytes]) -> str:
    digest = hashlib.sha256()
    for text in texts:
        digest.update(hashlib.sha256(text).digest())
    return digest.hexdigest()


def manifest_lines(manifest: RunManifest) -> list[str]:
    lines = [
        f"{manifest.id}\t{manifest.command}\t{manifest.mode}\t{manifest.started_at.isoformat()}",
        f"  spent {manifest.spent_usd:.4f} of {manifest.cap_usd:.2f} US dollars on {manifest.model}",
        f"  policy {manifest.policy_sha256[:12]}, prompts {manifest.prompts_sha256[:12]}, case format {manifest.case_format}",
    ]
    if manifest.replays is not None:
        lines.append(f"  replays {manifest.replays}")
    for candidate in manifest.candidates:
        subject = candidate.subject[:8]
        if candidate.function is None:
            subject = candidate.subject
        lines.append(f"  {subject}\t{candidate.outcome}\t{candidate.reason}")
    for journey in manifest.journeys:
        flagged = ""
        if journey.flags:
            flagged = f" (flags: {', '.join(journey.flags)})"
        lines.append(f"  {journey.seed} {journey.family}\t{journey.outcome}\t{journey.reason}{flagged}")
    for case in manifest.cases:
        lines.append(f"  wrote {case.key}")
    lines.extend(request_lines(manifest.requests))
    return lines


def miss_line(miss: CacheMiss) -> str:
    return f"cache miss at request {miss.request + 1}, {miss.block}: {miss.cause}, {miss.written_tokens} tokens written again, {miss.detail}"


def request_lines(requests: tuple[ModelCall, ...]) -> list[str]:
    if not requests:
        return []
    by_provider = Counter(call.usage.provider or "unrecorded" for call in requests)
    providers = ", ".join(f"{count} from {provider}" for provider, count in sorted(by_provider.items()))
    read = sum(call.usage.cache_read_tokens for call in requests)
    written = sum(call.usage.cache_write_tokens for call in requests)
    lines = [f"  {len(requests)} model requests ({providers}), {read} tokens read from the cache, {written} written"]
    lines.extend(plan_quota_lines(requests))
    lines.extend(f"  {miss_line(miss)}" for miss in cache_misses(requests))
    return lines


def plan_quota_lines(requests: tuple[ModelCall, ...]) -> list[str]:
    """The requests that went by Claude Code, whose price is the list price of the owner's plan quota and never a bill."""
    by_claude_code = [call for call in requests if call.route == "claude-code"]
    if not by_claude_code:
        return []
    count = len(by_claude_code)
    noun = "request"
    if count > 1:
        noun = "requests"
    price = sum(call.usage.cost_usd for call in by_claude_code)
    return [f"  {count} {noun} by Claude Code on the plan quota, {price:.4f} US dollars at list price, not billed"]


def status_lines(manifests: Iterable[RunManifest]) -> list[str]:
    lines = [line for manifest in manifests for line in manifest_lines(manifest)]
    if not lines:
        return ["the store holds no run"]
    return lines


def replay_differences(original: RunManifest, replayed: RunManifest) -> list[str]:
    """Each way the replay's written cases differ from the original's, byte for byte."""
    before = {case.key: case.files for case in original.cases}
    after = {case.key: case.files for case in replayed.cases}
    problems = [f"{key} was not written again" for key in sorted(before.keys() - after.keys())]
    problems += [f"{key} was written only by the replay" for key in sorted(after.keys() - before.keys())]
    for key in sorted(before.keys() & after.keys()):
        for path in sorted(before[key].keys() | after[key].keys()):
            if before[key].get(path) != after[key].get(path):
                problems.append(f"{key}/{path} differs")
    return problems
