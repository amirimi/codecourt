"""The request each model stage receives, built from exactly what that stage may read.

`frame` receives the cut's admitted view and nothing else, and its input manifest names every version and excerpt it
was given. The blind review receives the content before the decision as a reader meets it. `reveal` receives the
skeleton, what `frame` wrote, the labelled events and the numbered claims. The second review receives each sentence
with its claims and their evidence. Quoted project text always sits inside `<source>` tags.
"""

from __future__ import annotations

from collections import Counter

from curator.domain.claims import release_of, told_kind, version_label
from curator.domain.contracts import ArtifactVersion, Claim, Cut, Episode, Excerpt, FamilySpec, Frozen, HistoryEvent, SlotLimits
from curator.domain.distil import Excerpts
from curator.domain.drafts import FrameAnswer, excerpt_label, in_diff, numbered_lines
from curator.domain.evidence_text import text_key
from curator.domain.change_hunks import ChangeHunk, hunk_lines
from curator.domain.observed import executed
from curator.domain.offers import Anchor, Remark
from curator.domain.plan import Skeleton
from curator.domain.placeholders import PlaceholderContext, event_labels, labelled_events
from curator.domain.relations import revised_in_review
from curator.domain.release_notes import release_section


class Material(Frozen):
    """Everything one plan is composed from: the episode, the cut, its family, the excerpts, the text of every stored
    version by SHA-256, the changed test files at `reviewed`, the project's display name, and the shown change's
    hunks with each changed file at the base, from which a narrower option's partial version is built, and where each
    review comment sits in the change."""

    episode: Episode
    cut: Cut
    family: FamilySpec
    excerpts: Excerpts
    texts: dict[str, str]
    tests: dict[str, str]
    project: str
    hunks: tuple[ChangeHunk, ...]
    bases: dict[str, str]
    anchors: dict[str, Anchor]


class Brief(Frozen):
    content: str
    versions: tuple[str, ...]
    excerpts: tuple[str, ...]


class Located(Frozen):
    """One written sentence after the decision, with where it is shown."""

    label: str
    where: str
    rendered: str
    claims: tuple[int, ...]


SLOTS_BEFORE = ("situation", "context", "label", "detail")
SLOTS_AFTER = ("tab", "title", "text", "aside", "quote", "response", "payoff")


def limits_text(limits: SlotLimits, slots: tuple[str, ...]) -> str:
    lines = []
    for slot in slots:
        limit = limits.limit(slot)
        if limit is not None:
            lines.append(f"- {slot}: at most {limit.characters} characters, counting spaces and backticks, and {limit.sentences} sentences. Aim for {limit.characters * 4 // 5}.")
    return "\n".join(lines)


def source(label: str, text: str) -> str:
    return f'<source label="{label}">\n{text.strip()}\n</source>'


def executed_lines(episode: Episode, path: str, revision: str) -> set[int]:
    probes = {probe.id: probe for probe in episode.probes if probe.id in episode.discriminating}
    lines: set[int] = set()
    for observation in episode.observations:
        if observation.probe_id in probes and observation.revision == revision:
            lines |= executed(probes[observation.probe_id], observation).get(path, frozenset())
    return lines


def code_listing(material: Material, excerpt: Excerpt, marked: bool) -> list[str]:
    blocks = []
    for side, chosen in (("before", excerpt.before), ("after", excerpt.after)):
        if chosen is None:
            continue
        executed: set[int] = set()
        if marked:
            executed = executed_lines(material.episode, excerpt.path, chosen.revision)
        rows = []
        listed = numbered_lines(material.excerpts, excerpt, side)
        visible = dict(zip(("before", "after"), in_diff(material.excerpts, excerpt), strict=True))[side]
        seen = Counter(text.strip() for _, text in listed)
        for position, (number, text) in enumerate(listed):
            if number is None or position not in visible:
                rows.append(f"{'':>6} | {text.rstrip()}")
                continue
            marker = " "
            if seen[text.strip()] > 1:
                marker = "="
            elif number in executed:
                marker = ">"
            rows.append(f"{marker}{number:>5} | {text.rstrip()}")
        body = "\n".join(rows) or "(nothing: the shown members do not exist on this side)"
        blocks.append(f'<code label="{excerpt_label(excerpt)}" path="{excerpt.path}" side="{side}" revision="{chosen.revision[:8]}">\n{body}\n</code>')
    return blocks


def code_section(material: Material, marked: bool) -> str:
    blocks = []
    for excerpt in material.excerpts.excerpts:
        heading = "Changed file shown at entry"
        if excerpt.kind == "view":
            heading = f"View a reader may open: {excerpt.view}"
        blocks.append(f"### {heading}: {excerpt.path}")
        blocks += code_listing(material, excerpt, marked)
    return "\n".join(blocks)


def shown_text(material: Material, version: ArtifactVersion) -> str | None:
    """The part of an admitted version the blind stage reads directly. Code is read through the excerpts."""
    if version.text_sha256 is None or version.text_sha256 not in material.texts:
        return None
    text = material.texts[version.text_sha256]
    match version.kind:
        case "pull" | "issue" | "commit":
            return text
        case "blob":
            tag = release_of(material.episode, version.id)
            if tag is None:
                return None
            section = release_section(text, tag)
            assert section is not None, f"assembly quotes {version.native_id} only with a section for {tag}"
            return text[section.start:section.end]
        case _:
            return None


def excerpt_versions(excerpts: Excerpts) -> set[str]:
    found = set()
    for excerpt in excerpts.excerpts:
        for side in (excerpt.before, excerpt.after):
            if side is not None:
                found.add(side.blob_version)
    return found


def frame_context(material: Material) -> PlaceholderContext:
    admitted = [material.episode.version(version_id) for version_id in material.cut.admitted]
    return PlaceholderContext(
        project=material.project,
        pulls=frozenset(int(version.native_id) for version in admitted if version is not None and version.kind == "pull"),
        issues=frozenset(int(version.native_id) for version in admitted if version is not None and version.kind == "issue"),
        releases=frozenset(),
        events={},
        advisories={},
    )


def version_name(material: Material, version_id: str | None) -> str:
    if version_id is None:
        return "none"
    version = material.episode.version(version_id)
    if version is None:
        return version_id
    return version_label(version)


def event_name(material: Material, event: HistoryEvent) -> str:
    if event.release is not None:
        return f"release {event.release}"
    return version_name(material, event.subject)


def earlier_events(material: Material) -> list[str]:
    admitted = set(material.cut.admitted)
    lines = []
    for event in sorted(material.episode.events, key=lambda entry: entry.at):
        if event.subject in admitted and event.at < material.cut.boundary:
            lines.append(f"- {event.at.date().isoformat()}: {told_kind(material.episode, event)}, {event_name(material, event)}")
    return lines


def labels_text(material: Material) -> str:
    return ", ".join(dict.fromkeys(excerpt_label(excerpt) for excerpt in material.excerpts.excerpts))


def premise_line(material: Material) -> str:
    """The reader meets no failure before deciding, which sets what the opening may say (B1)."""
    return "Reader's premise: the reader has met no failure. Nothing may name one."


def title_line(material: Material) -> str:
    """The change's title and the moment it is read at, which for a change revised in its review comes before the merge."""
    if revised_in_review(material.cut, material.episode.cuts):
        return f"The change's title while it was under review: {material.cut.subject_title}"
    return f"The change's title when it was merged: {material.cut.subject_title}"


def opening_quotes(material: Material, skeleton: Skeleton) -> list[str]:
    """The report a reader meets at entry, as the quoted paragraphs."""
    found = []
    for quote in skeleton.entry_quotes:
        version = material.episode.version(quote.version_id)
        assert version is not None
        key = text_key(version)
        text = None
        if key is not None:
            text = material.texts.get(key)
        if text is not None:
            found.append(source(version_label(version), text[quote.start:quote.end]))
    return found


def option_lines(roles: tuple[str, ...], hunks: tuple[int, ...]) -> list[str]:
    """The options code offers, in order, and what a narrower one keeps."""
    lines = [f"Options to word, one each, in this order: {', '.join(roles)}"]
    if "accept_narrower" in roles:
        lines.append(f"The accept_narrower option ships exactly hunks {', '.join(str(number) for number in hunks)} of the change and none of the others.")
    return lines


def request_section(request: Remark | None, material: Material) -> list[str]:
    if request is None:
        return []
    version = material.episode.version(request.version)
    assert version is not None, "a request quotes a version of the episode"
    return ["## What the request option asks for, in the participant's words", source(version_label(version), request.sentence)]


def frame_brief(material: Material, limits: SlotLimits, skeleton: Skeleton, hunks: tuple[int, ...], request: Remark | None) -> Brief:
    """The admitted view as one request, with the options code offers, and the versions and excerpts it holds."""
    given: list[str] = []
    sources = []
    for version_id in material.cut.admitted:
        version = material.episode.version(version_id)
        if version is None:
            continue
        text = shown_text(material, version)
        if text is not None:
            given.append(version_id)
            sources.append(source(version_label(version), text))
    from_code = excerpt_versions(material.excerpts) & set(material.cut.admitted)
    context = frame_context(material)
    parts = [
        "<request>",
        f"Repository: {material.episode.profile}. {title_line(material)}",
        *option_lines(skeleton.roles, hunks),
        premise_line(material),
        *framing_lines(material.family),
        f"Words you must not use before the decision, nor their other forms: {', '.join(material.family.outcome_words)}",
        f"Excerpt labels for cites: {labels_text(material)}",
        f"Placeholders you may use: {', '.join([f'{{pr:{n}}}' for n in sorted(context.pulls)] + [f'{{issue:{n}}}' for n in sorted(context.issues)]) or 'none'}",
        "Limits:",
        limits_text(limits, SLOTS_BEFORE),
        "</request>",
        "## The code",
        code_section(material, marked=False),
        *hunk_section(skeleton.roles, material.hunks),
        *request_section(request, material),
        "## What a reviewer could read",
        *sources,
    ]
    opening = opening_quotes(material, skeleton)
    if opening:
        parts += ["## The report the reader reads first, beside the code", *opening]
    events = earlier_events(material)
    if events:
        parts += ["## Earlier events a reader already knows", *events]
    return Brief(content="\n\n".join(parts), versions=tuple(sorted(set(given) | from_code)), excerpts=tuple(excerpt.id for excerpt in material.excerpts.excerpts))


def hunk_section(roles: tuple[str, ...], hunks: tuple[ChangeHunk, ...]) -> list[str]:
    if "accept_narrower" not in roles:
        return []
    return ["## The change's hunks, by number", "\n".join(hunk_lines(hunks))]


def options_text(answer: FrameAnswer) -> str:
    return "\n".join(f"- {option.label}: {option.detail}" for option in answer.options)


def roled_options_text(answer: FrameAnswer) -> str:
    return "\n".join(f"- {option.role} response compares this option: {option.label}. {option.detail}" for option in answer.options)


def blind_brief(material: Material, answer: FrameAnswer, skeleton: Skeleton) -> Brief:
    parts = [
        premise_line(material),
        *[f"The report shown first:\n{quote}" for quote in opening_quotes(material, skeleton)],
        f"Title: {material.cut.subject_title}",
        f"Topic: {answer.topic}",
        f"Area: {answer.area}",
        f"Situation: {answer.situation}",
        f"Context: {answer.context}",
        "## The code",
        code_section(material, marked=False),
        "## The options",
        options_text(answer),
    ]
    return Brief(content="\n\n".join(parts), versions=tuple(sorted(excerpt_versions(material.excerpts))), excerpts=tuple(excerpt.id for excerpt in material.excerpts.excerpts))


def reveal_context(material: Material) -> PlaceholderContext:
    versions = material.episode.versions
    advisories = sorted(version.native_id for version in versions if version.kind == "advisory")
    return PlaceholderContext(
        project=material.project,
        pulls=frozenset(int(version.native_id) for version in versions if version.kind == "pull"),
        issues=frozenset(int(version.native_id) for version in versions if version.kind == "issue"),
        releases=frozenset(event.release for event in material.episode.events if event.release is not None),
        events=labelled_events(material.episode),
        advisories={f"A{index}": identifier for index, identifier in enumerate(advisories, start=1)},
    )


def beat_labels(skeleton: Skeleton) -> dict[str, str]:
    return {beat.id: f"R{index}" for index, beat in enumerate(skeleton.told(), start=1)}


def event_lines(material: Material) -> list[str]:
    labels = event_labels(material.episode)
    lines = []
    for label, event_id in labels.items():
        event = material.episode.event(event_id)
        assert event is not None
        lines.append(f"- {label}: {told_kind(material.episode, event)}, {event_name(material, event)}, on {event.at.date().isoformat()}")
    return lines


def claim_lines(claims: tuple[Claim, ...], labels: dict[str, str]) -> list[str]:
    """Each claim numbered, with its kind, and for an event's claim the label its date placeholder uses."""
    by_event = {event_id: label for label, event_id in labels.items()}
    lines = []
    for number, claim in enumerate(claims, start=1):
        text = claim.text
        if claim.kind == "attributed_position":
            text = source(claim.text.split(" says: ")[0], claim.text.split(" says: ", 1)[1])
        tag = claim.kind
        if claim.event is not None and claim.event in by_event:
            tag = f"{claim.kind}, event {by_event[claim.event]}"
        lines.append(f"{number}. [{tag}] {text}")
    return lines


def beat_lines(material: Material, skeleton: Skeleton, claims: tuple[Claim, ...]) -> list[str]:
    labels = beat_labels(skeleton)
    events = {event_id: label for label, event_id in event_labels(material.episode).items()}
    lines = []
    for beat in skeleton.told():
        if beat.by_code:
            lines.append(f"- {labels[beat.id]}: phase {beat.phase}, tells event {events.get(beat.event or '', '?')}. Written by code: return no entry for it.")
            continue
        quotable = [
            str(number) for number, claim in enumerate(claims, start=1)
            if claim.kind == "attributed_position" and claim.refs[0].version_id == beat.quote_source
        ]
        source_name = version_name(material, beat.quote_source)
        must = ""
        if beat.cites_executed:
            must = " Must cite an executed line, marked `>`."
        lines.append(f"- {labels[beat.id]}: phase {beat.phase}, tells event {events.get(beat.event or '', '?')}. Quotes {source_name}, from claims {', '.join(quotable)}.{must}")
    return lines


def role_lines(material: Material, answer: FrameAnswer) -> list[str]:
    options = {option.role: option for option in answer.options}
    lines = []
    for role in material.family.option_roles:
        option = options.get(role.key)
        if option is not None:
            lines.append(f"- {role.key} (claims of kind {', '.join(sorted(role.response_claims))}): {option.label}. {option.detail}")
    return lines


def placeholder_lines(context: PlaceholderContext) -> list[str]:
    return [
        f"- pull requests: {', '.join(str(number) for number in sorted(context.pulls))}",
        f"- issues: {', '.join(str(number) for number in sorted(context.issues))}",
        f"- releases: {', '.join(sorted(context.releases))}",
        f"- events: {', '.join(context.events)}",
        f"- advisories: {', '.join(context.advisories) or 'none'}",
    ]


def lesson_lines(family: FamilySpec) -> list[str]:
    """What the payoff draws from, for a family whose payoff differs from the default rule."""
    if family.lesson is None:
        return []
    return ["Payoff:", family.lesson]


def framing_lines(family: FamilySpec) -> list[str]:
    """What the family's opening needs said, for a family whose decision differs from the shared prompt's."""
    if family.framing is None:
        return []
    return ["This decision:", family.framing]


def telling_lines(family: FamilySpec) -> list[str]:
    if family.telling is None:
        return []
    return ["The beats and responses:", family.telling]


def review_lesson(family: FamilySpec) -> list[str]:
    if family.lesson is None:
        return []
    return [f"## What the payoff draws from\n\n{family.lesson}"]


def reveal_brief(material: Material, skeleton: Skeleton, claims: tuple[Claim, ...], answer: FrameAnswer, limits: SlotLimits) -> Brief:
    parts = [
        "<request>",
        f"Repository: {material.episode.profile}. Change: {material.cut.subject_title}",
        f"Excerpt labels for cites: {labels_text(material)}",
        "Beats in order, each to write unless code writes it:",
        *beat_lines(material, skeleton, claims),
        "Roles and what the reader saw for each:",
        *role_lines(material, answer),
        "Placeholders you may use:",
        *placeholder_lines(reveal_context(material)),
        "Limits:",
        limits_text(limits, SLOTS_AFTER),
        *lesson_lines(material.family),
        *telling_lines(material.family),
        "</request>",
        f"## What the reader saw before deciding\n\nTopic: {answer.topic}\n\nSituation: {answer.situation}\n\nContext: {answer.context}",
        "## The code, lines a discriminating probe executed marked `>`",
        code_section(material, marked=True),
        "## Events",
        *event_lines(material),
        "## Claims",
        *claim_lines(claims, event_labels(material.episode)),
    ]
    versions = {ref.version_id for claim in claims for ref in claim.refs} | excerpt_versions(material.excerpts)
    return Brief(content="\n".join(parts), versions=tuple(sorted(versions)), excerpts=tuple(excerpt.id for excerpt in material.excerpts.excerpts))


def evidence_lines(material: Material, claims: tuple[Claim, ...], used: set[int]) -> list[str]:
    return [line for number, line in enumerate(claim_lines(claims, event_labels(material.episode)), start=1) if number in used]


def review_brief(material: Material, sentences: tuple[Located, ...], quotes: dict[str, str], answer: FrameAnswer, claims: tuple[Claim, ...], central: int) -> Brief:
    used = {number for sentence in sentences for number in sentence.claims} | {central}
    parts = [
        "## Sentences",
        *[f"- {sentence.label} ({sentence.where}): {sentence.rendered} [claims {', '.join(str(number) for number in sentence.claims)}]" for sentence in sentences],
        "## Quotes each beat shows",
        *[source(label, text) for label, text in quotes.items()],
        "## The options the reader chose among, by role",
        roled_options_text(answer),
        f"## The central claim\n\nClaim {central}: {claims[central - 1].text}",
        *review_lesson(material.family),
        "## Claims and their evidence",
        *evidence_lines(material, claims, used),
    ]
    versions = {ref.version_id for number in used for ref in claims[number - 1].refs}
    return Brief(content="\n".join(parts), versions=tuple(sorted(versions)), excerpts=())

