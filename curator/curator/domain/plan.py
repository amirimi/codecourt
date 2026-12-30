"""The skeletons of section 9: which beats exist, in what order, which event each tells, which source it quotes and
what each discloses, decided by code from the episode so the model never chooses them.

Every skeleton opens with the change at its cut and its views, then one decision with one option per role of the
family. The introducing change's skeleton reveals the first release that holds it when that precedes the report, else
its merge, then tells the report, any advisory, and the fix's release or merge or revert. The held change's skeleton
reveals its merge, then its first release when a tag holds it, and code writes the end state at the newest change to
the function into the last beat, so it tells no report and no correction. The revised change's skeleton reveals the
reviewer's comment, then tells the merge and the first release. The correction's skeleton
reveals the fix's merge, then its release when a tag holds it. The repair's skeleton shows the report at entry, as a
quote of its opening paragraphs, then reveals the fix's merge and its release when a tag holds it. A beat that tells
only a merge or a release is written by code from its event, and the model writes every other beat. Skeletons are
looked up by the name a family record gives in `skeleton`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime

from curator.domain.contracts import ArtifactVersion, Cut, Episode, EvidenceRef, Excerpt, Exhibit, FamilySpec, Frozen, HistoryEvent, Phase, short_id
from curator.domain.distil import Excerpts
from curator.domain.evidence_text import MAX_SAVED_SOURCE, leading_paragraphs, sha256_of, text_key
from curator.domain.relations import correcting_changes
from curator.domain.outcome import Abstain

CODE_TOLD = ("merged", "released")

class SkeletonBeat(Frozen):
    """One beat as code lays it out, before any prose: its exhibits, the event it tells, the version it must quote,
    whether it must cite a line a discriminating probe executed, and whether code writes it."""

    id: str
    phase: Phase
    exhibits: tuple[str, ...]
    event: str | None
    quote_source: str | None
    cites_executed: bool
    by_code: bool


class Skeleton(Frozen):
    """The beats, exhibits and decision of one plan, with the quotes it shows before any prose: a repair's report."""

    family: str
    cut: str
    exhibits: tuple[Exhibit, ...]
    beats: tuple[SkeletonBeat, ...]
    decision: str
    roles: tuple[str, ...]
    entry_quotes: tuple[EvidenceRef, ...] = ()

    def quote_sources(self) -> tuple[str, ...]:
        return tuple(beat.quote_source for beat in self.beats if beat.quote_source is not None)

    def beat(self, beat_id: str) -> SkeletonBeat | None:
        return next((beat for beat in self.beats if beat.id == beat_id), None)

    def told(self) -> tuple[SkeletonBeat, ...]:
        return tuple(beat for beat in self.beats if beat.phase in ("reveal", "after"))

    def written(self) -> tuple[SkeletonBeat, ...]:
        """The told beats the model writes."""
        return tuple(beat for beat in self.told() if not beat.by_code)


SkeletonRule = Callable[[Episode, Cut, FamilySpec, Excerpts, Mapping[str, str]], Skeleton | Abstain]


def available(episode: Episode, excerpt: Excerpt) -> datetime | None:
    moments = []
    for side in (excerpt.before, excerpt.after):
        if side is None:
            continue
        version = episode.version(side.blob_version)
        if version is None or version.available_by is None:
            return None
        moments.append(version.available_by)
    return max(moments)


def code_exhibit(episode: Episode, excerpt: Excerpt) -> Exhibit:
    if excerpt.kind == "change":
        return Exhibit(id=short_id("exhibit", excerpt.id), kind="code", ref=excerpt.id, disclose="entry", available_by=available(episode, excerpt))
    return Exhibit(id=short_id("exhibit", excerpt.id), kind="view", ref=excerpt.id, disclose="on_request", available_by=available(episode, excerpt))


def event_exhibit(event: HistoryEvent) -> Exhibit:
    return Exhibit(id=short_id("exhibit", event.id), kind="event", ref=event.id, disclose="after_decision", available_by=event.at)


def merged_event(episode: Episode, subject: str) -> HistoryEvent | None:
    return next((event for event in episode.events if event.kind == "merged" and event.subject == subject), None)


def earliest(events: list[HistoryEvent]) -> HistoryEvent | None:
    if not events:
        return None
    return min(events, key=lambda event: (event.at, event.id))


def related(episode: Episode, kind: str, source: str | None, target: str | None) -> set[str]:
    """The other end of every relationship of a kind from a source or to a target, explicit or corroborated."""
    found = set()
    for relationship in episode.relationships:
        if relationship.kind != kind or relationship.state not in ("explicit", "corroborated"):
            continue
        if source is not None and relationship.source == source:
            found.add(relationship.target)
        if target is not None and relationship.target == target:
            found.add(relationship.source)
    return found


def first_release(episode: Episode, subject: str) -> HistoryEvent | None:
    """The first release that holds the subject and has notes a beat may quote. A release known only by its tag has
    nothing quotable, so no beat tells it."""
    notes = related(episode, "releases", None, subject)
    return earliest([event for event in episode.events if event.kind == "released" and event.subject in notes and quotable(episode, event.subject)])


def quotable(episode: Episode, version_id: str) -> bool:
    version = episode.version(version_id)
    return version is not None and version.use == "quote"


def correction_of(episode: Episode, subject: str) -> str | None:
    fixes = correcting_changes(episode, subject, "corrects")
    if not fixes:
        return None
    return fixes[0]


def report_of(episode: Episode) -> HistoryEvent | None:
    """The fix's report. Step 5 of assembly records one, from an issue the fix closes, an advisory that names it, or
    the fix's own description."""
    reports = [event for event in episode.events if event.kind == "reported"]
    assert len(reports) <= 1, "assembly records one report, the fix's"
    return earliest(reports)


def advisory_of(episode: Episode, fix: str) -> HistoryEvent | None:
    naming = related(episode, "references", None, fix)
    return earliest([event for event in episode.events if event.kind == "disclosed" and event.subject in naming])


def revert_of(episode: Episode, subject: str) -> HistoryEvent | None:
    reverting = set(correcting_changes(episode, subject, "reverts"))
    return earliest([event for event in episode.events if event.kind == "reverted" and event.subject in reverting])


def opening(episode: Episode, cut: Cut, family: FamilySpec, excerpts: Excerpts) -> tuple[list[Exhibit], list[SkeletonBeat], str]:
    """The entry, explore and decide beats every skeleton of these families opens with."""
    changes = [code_exhibit(episode, excerpt) for excerpt in excerpts.changes()]
    views = [code_exhibit(episode, excerpt) for excerpt in excerpts.views()]
    beats = [SkeletonBeat(id=f"{cut.id}:entry", phase="entry", exhibits=tuple(exhibit.id for exhibit in changes), event=None, quote_source=None, cites_executed=False, by_code=False)]
    if views:
        beats.append(SkeletonBeat(id=f"{cut.id}:explore", phase="explore", exhibits=tuple(exhibit.id for exhibit in views), event=None, quote_source=None, cites_executed=False, by_code=False))
    decision = short_id("decision", cut.id, family.key)
    beats.append(SkeletonBeat(id=f"{cut.id}:decide", phase="decide", exhibits=(), event=None, quote_source=None, cites_executed=False, by_code=False))
    return [*changes, *views], beats, decision


def told(cut: Cut, phase: Phase, event: HistoryEvent, cites_executed: bool) -> SkeletonBeat:
    return SkeletonBeat(
        id=f"{cut.id}:{phase}:{event.id}",
        phase=phase,
        exhibits=(short_id("exhibit", event.id),),
        event=event.id,
        quote_source=event.subject,
        cites_executed=cites_executed,
        by_code=event.kind in CODE_TOLD,
    )


def skeleton(cut: Cut, family: FamilySpec, exhibits: list[Exhibit], beats: list[SkeletonBeat], decision: str, events: list[HistoryEvent]) -> Skeleton:
    return Skeleton(
        family=family.key,
        cut=cut.id,
        exhibits=(*exhibits, *(event_exhibit(event) for event in events)),
        beats=tuple(beats),
        decision=decision,
        roles=tuple(role.key for role in family.option_roles),
    )


def merged_then_corrected(episode: Episode, cut: Cut, family: FamilySpec, excerpts: Excerpts, texts: Mapping[str, str]) -> Skeleton | Abstain:
    """The change as merged, then its first release or merge, the report, any advisory, the correction, and each later
    link of the chain in order."""
    merge = merged_event(episode, cut.subject)
    if merge is None:
        return Abstain(reason="source_gap", stage="plan", detail="the change has no merge event")
    fix = correction_of(episode, cut.subject)
    if fix is None:
        return Abstain(reason="fix_without_introducer", stage="plan", detail="no corroborated correction of the change")
    report = report_of(episode)
    if report is None:
        return Abstain(reason="no_report", stage="plan", detail="the correction closes no reported issue")
    release = first_release(episode, cut.subject)
    revealed = merge
    if release is not None and release.at < report.at:
        revealed = release
    exhibits, beats, decision = opening(episode, cut, family, excerpts)
    events = [revealed, report]
    beats.append(told(cut, "reveal", revealed, False))
    beats.append(told(cut, "after", report, True))
    advisory = advisory_of(episode, fix)
    if advisory is not None:
        events.append(advisory)
        beats.append(told(cut, "after", advisory, False))
    closing = first_release(episode, fix) or merged_event(episode, fix) or revert_of(episode, cut.subject)
    if closing is not None:
        events.append(closing)
        beats.append(told(cut, "after", closing, False))
    for link in episode.chain:
        event = episode.event(link.event)
        assert event is not None, "every chain link names an event of the episode"
        events.append(event)
        beats.append(told(cut, "after", event, False))
    return skeleton(cut, family, exhibits, beats, decision, events)


def observed_newest(episode: Episode) -> bool:
    return episode.newest is not None and any(item.revision == episode.newest and item.probe_id in episode.discriminating for item in episode.observations)


def merged_then_held(episode: Episode, cut: Cut, family: FamilySpec, excerpts: Excerpts, texts: Mapping[str, str]) -> Skeleton | Abstain:
    """The change as merged, then its first release when a tag holds it. The end state at the newest change to the
    function closes the last beat."""
    merge = merged_event(episode, cut.subject)
    if merge is None:
        return Abstain(reason="source_gap", stage="plan", detail="the change has no merge event")
    if episode.end != "held" or not observed_newest(episode):
        return Abstain(reason="unknown", stage="plan", detail="no discriminating probe was observed at the newest change to the function")
    exhibits, beats, decision = opening(episode, cut, family, excerpts)
    events = [merge]
    beats.append(told(cut, "reveal", merge, False))
    release = first_release(episode, cut.subject)
    if release is not None:
        events.append(release)
        beats.append(told(cut, "after", release, False))
    return skeleton(cut, family, exhibits, beats, decision, events)


def the_correction(episode: Episode, cut: Cut, family: FamilySpec, excerpts: Excerpts, texts: Mapping[str, str]) -> Skeleton | Abstain:
    """The fix against the code the previous journey showed, then its merge and its release when a tag holds it."""
    merge = merged_event(episode, cut.subject)
    if merge is None:
        return Abstain(reason="source_gap", stage="plan", detail="the correction has no merge event")
    exhibits, beats, decision = opening(episode, cut, family, excerpts)
    events = [merge]
    beats.append(told(cut, "reveal", merge, False))
    release = first_release(episode, cut.subject)
    if release is not None:
        events.append(release)
        beats.append(told(cut, "after", release, False))
    return skeleton(cut, family, exhibits, beats, decision, events)


def revised_then_merged(episode: Episode, cut: Cut, family: FamilySpec, excerpts: Excerpts, texts: Mapping[str, str]) -> Skeleton | Abstain:
    """The change as a reviewer saw it, then the reviewer's comment, the merge of the revised change and its first
    release when a tag holds it."""
    objection = episode.objection
    merge = merged_event(episode, cut.subject)
    if objection is None or merge is None:
        return Abstain(reason="source_gap", stage="plan", detail="the episode holds no review comment and merge of the change")
    comment = episode.event(objection.event)
    assert comment is not None, "an objection names an event of the episode"
    exhibits, beats, decision = opening(episode, cut, family, excerpts)
    events = [comment, merge]
    beats.append(told(cut, "reveal", comment, True))
    beats.append(told(cut, "after", merge, False))
    release = first_release(episode, cut.subject)
    if release is not None:
        events.append(release)
        beats.append(told(cut, "after", release, False))
    return skeleton(cut, family, exhibits, beats, decision, events)


def admissible_report(version: ArtifactVersion | None, cut: Cut, texts: Mapping[str, str]) -> EvidenceRef | None:
    """The opening paragraphs of a version a reader may meet at entry: available by the boundary on a proven basis,
    quotable, and holding text."""
    if version is None or version.use != "quote" or version.availability_basis == "unknown":
        return None
    if version.available_by is None or version.available_by > cut.boundary:
        return None
    key = text_key(version)
    text = None
    if key is not None:
        text = texts.get(key)
    if not text or not text.strip():
        return None
    found = leading_paragraphs(text, MAX_SAVED_SOURCE)
    if found is None:
        return None
    start, end = found
    return EvidenceRef(version_id=version.id, start=start, end=end, sha256=sha256_of(text[start:end]))


def entry_report(episode: Episode, cut: Cut, texts: Mapping[str, str]) -> EvidenceRef | None:
    """The report a repair opens with: the issue or advisory the fix answers, else the fix's own description."""
    report = report_of(episode)
    if report is not None:
        found = admissible_report(episode.version(report.subject), cut, texts)
        if found is not None:
            return found
    return admissible_report(episode.version(cut.subject), cut, texts)


def the_repair(episode: Episode, cut: Cut, family: FamilySpec, excerpts: Excerpts, texts: Mapping[str, str]) -> Skeleton | Abstain:
    """The report as a quote and the fix as proposed against its own base, then the fix's merge and its release when
    a tag holds it."""
    merge = merged_event(episode, cut.subject)
    if merge is None:
        return Abstain(reason="source_gap", stage="plan", detail="the repair has no merge event")
    quote = entry_report(episode, cut, texts)
    if quote is None:
        return Abstain(reason="no_admissible_report", stage="plan", detail="neither the report nor the fix's description may be shown before the decision")
    version = episode.version(quote.version_id)
    assert version is not None
    exhibit = Exhibit(id=short_id("exhibit", quote.sha256, "entry"), kind="quote", ref=quote.sha256, disclose="entry", available_by=version.available_by)
    exhibits, beats, decision = opening(episode, cut, family, excerpts)
    beats[0] = beats[0].model_copy(update={"exhibits": (exhibit.id, *beats[0].exhibits)})
    events = [merge]
    beats.append(told(cut, "reveal", merge, False))
    release = first_release(episode, cut.subject)
    if release is not None:
        events.append(release)
        beats.append(told(cut, "after", release, False))
    laid = skeleton(cut, family, [exhibit, *exhibits], beats, decision, events)
    return laid.model_copy(update={"entry_quotes": (quote,)})


SKELETONS: dict[str, SkeletonRule] = {
    "merged_then_corrected": merged_then_corrected,
    "merged_then_held": merged_then_held,
    "revised_then_merged": revised_then_merged,
    "the_correction": the_correction,
    "the_repair": the_repair,
}
