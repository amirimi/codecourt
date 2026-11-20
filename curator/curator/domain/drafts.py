"""What the writer and the reviewers return, and the stage's own checks on it (section 9).

Every model reply is schema-valid data, and code resolves every reference in it before anything is kept: a cited line
must be a shown line, a claim number must name a built claim, a quote is chosen by the claims that hold its first and
last sentences and code copies the span's offsets from them, and every placeholder must resolve. Slots are held to the
adapter's limits of length and sentences. The gates themselves are decided elsewhere.
"""

from __future__ import annotations

import difflib
from collections.abc import Callable
from typing import Literal

from pydantic import Field

from curator.domain.contracts import Claim, Episode, EvidenceRef, Excerpt, FamilySpec, Frozen, Grounding, Sentence, SlotLimits, Verdict, sha256_text
from curator.domain.distil import Excerpts
from curator.domain.change_hunks import ChangeHunk, kept_problem
from curator.domain.elision import marker_count
from curator.domain.evidence_text import quote_fits
from curator.domain.placeholders import PlaceholderContext, Refused, render


Side = Literal["before", "after"]
DIFF_CONTEXT = 3
BlindRule = Literal["B1", "B2", "B3", "B4", "B5"]
RevealRule = Literal["U1", "U2", "U3", "U4", "U5"]


class LineCite(Frozen):
    excerpt: str = Field(description="The excerpt's label exactly as its code block's label attribute gives it, such as a file's short name or a view's name. Never the line's text.")
    side: Side = Field(description="before or after, as the code block's side attribute gives it. A view has only after.")
    line: int = Field(description="The line number printed at the start of the cited line.")


class FrameOption(Frozen):
    role: str
    label: str
    detail: str
    grounding: Grounding
    cites: tuple[LineCite, ...]
    hunks: tuple[int, ...]
    request: str


class FrameAnswer(Frozen):
    topic: str
    area: str
    situation: str
    context: str
    options: tuple[FrameOption, ...]


class FrameDraftOption(Frozen):
    """One option as the frame stage returns it: three labels and three details, best first. A narrower option names
    the hunks it keeps, and a request quotes the participant's words it rests on. Every other option leaves both
    empty."""

    role: str
    labels: tuple[str, ...]
    details: tuple[str, ...]
    grounding: Grounding
    cites: tuple[LineCite, ...]
    hunks: tuple[int, ...]
    request: str


class FrameReply(Frozen):
    """What the frame stage returns: three candidates for every slot, best first, and the options. Code keeps the first
    candidate of each slot that passes its checks."""

    topics: tuple[str, ...]
    areas: tuple[str, ...]
    situations: tuple[str, ...]
    contexts: tuple[str, ...]
    options: tuple[FrameDraftOption, ...]


class BlindFinding(Frozen):
    rule: BlindRule
    verdict: Verdict
    cites: tuple[str, ...]
    note: str


class BlindReview(Frozen):
    findings: tuple[BlindFinding, ...]


class DraftSentence(Frozen):
    template: str
    claims: tuple[int, ...]


class RevealBeat(Frozen):
    beat: str
    tab: tuple[DraftSentence, ...]
    title: tuple[DraftSentence, ...]
    text: tuple[DraftSentence, ...]
    aside: tuple[DraftSentence, ...]
    quote_first: int
    quote_last: int
    cites: tuple[LineCite, ...]


class RevealResponse(Frozen):
    role: str
    sentences: tuple[DraftSentence, ...]


class RevealAnswer(Frozen):
    beats: tuple[RevealBeat, ...]
    responses: tuple[RevealResponse, ...]
    payoff: tuple[DraftSentence, ...]


class SentenceVerdict(Frozen):
    sentence: str = Field(description="The sentence's label exactly as listed, such as S3. Never the sentence's text.")
    verdict: Verdict
    claims: tuple[int, ...]
    note: str


class RevealFinding(Frozen):
    rule: RevealRule
    verdict: Verdict
    cites: tuple[str, ...]
    note: str


class RevealReview(Frozen):
    sentences: tuple[SentenceVerdict, ...]
    findings: tuple[RevealFinding, ...]


class ShownLine(Frozen):
    ref: EvidenceRef
    text: str


def excerpt_label(excerpt: Excerpt) -> str:
    if excerpt.view is not None:
        return excerpt.view
    return excerpt.name


def numbered_lines(excerpts: Excerpts, excerpt: Excerpt, side: Side) -> list[tuple[int | None, str]]:
    """The excerpt side's lines, each with the upstream line number it was cut from. A marker line stands for lines
    not shown and has no number."""
    chosen = excerpt.after
    if side == "before":
        chosen = excerpt.before
    if chosen is None:
        return []
    lines = excerpts.texts[chosen.sha256].splitlines(keepends=True)
    numbers = iter([number for start, end in chosen.kept for number in range(start, end + 1)])
    found: list[tuple[int | None, str]] = []
    for line in lines:
        if chosen.markers and marker_count(line) is not None:
            found.append((None, line))
        else:
            found.append((next(numbers), line))
    assert next(numbers, None) is None, f"{excerpt.path} {side} does not match its kept ranges"
    return found


def in_diff(excerpts: Excerpts, excerpt: Excerpt) -> tuple[frozenset[int], frozenset[int]]:
    """The positions of each side's lines that LiCode's diff of a change shows: every changed line and the
    `DIFF_CONTEXT` lines around it. A view is shown whole."""
    after = excerpts.texts[excerpt.after.sha256].splitlines()
    if excerpt.kind == "view":
        return frozenset(), frozenset(range(len(after)))
    before: list[str] = []
    if excerpt.before is not None:
        before = excerpts.texts[excerpt.before.sha256].splitlines()
    old: set[int] = set()
    new: set[int] = set()
    for group in difflib.SequenceMatcher(a=before, b=after, autojunk=False).get_grouped_opcodes(DIFF_CONTEXT):
        for _, i1, i2, j1, j2 in group:
            old |= set(range(i1, i2))
            new |= set(range(j1, j2))
    return frozenset(old), frozenset(new)


def shown_lines(excerpts: Excerpts) -> dict[tuple[str, str, int], ShownLine]:
    """Every line a reader is shown and may cite, keyed by excerpt label, side and upstream line number: a change's
    lines inside LiCode's diff, and every line of a view."""
    shown: dict[tuple[str, str, int], ShownLine] = {}
    for excerpt in excerpts.excerpts:
        visible = dict(zip(("before", "after"), in_diff(excerpts, excerpt), strict=True))
        for side in ("before", "after"):
            chosen = excerpt.after
            if side == "before":
                chosen = excerpt.before
            if chosen is None:
                continue
            for position, (number, text) in enumerate(numbered_lines(excerpts, excerpt, side)):
                if number is None or position not in visible[side]:
                    continue
                ref = EvidenceRef(version_id=chosen.blob_version, start=number, end=number, sha256=sha256_text(text))
                shown[(excerpt_label(excerpt), side, number)] = ShownLine(ref=ref, text=text)
    return shown


def resolve_cites(cites: tuple[LineCite, ...], shown: dict[tuple[str, str, int], ShownLine], where: str) -> tuple[tuple[EvidenceRef, ...], list[str]]:
    refs: list[EvidenceRef] = []
    problems: list[str] = []
    labels = sorted({label for label, _, _ in shown})
    for cite in cites:
        found = shown.get((cite.excerpt, cite.side, cite.line))
        if found is None:
            problems.append(
                f"{where} cites {cite.excerpt} {cite.side} line {cite.line}, which is not a shown line;"
                f" name the excerpt by its label, one of {', '.join(labels)}, and the line by its printed number"
            )
            continue
        twins = [line for (label, side, line), other in shown.items() if (label, side) == (cite.excerpt, cite.side) and line != cite.line and other.text.strip() == found.text.strip()]
        if twins:
            problems.append(f"{where} cites {cite.excerpt} {cite.side} line {cite.line}, whose text also stands on line {twins[0]}; cite a line whose text occurs once")
            continue
        refs.append(found.ref)
    return tuple(refs), problems


def slot_problems(slot: str, text: str, limits: SlotLimits, where: str) -> list[str]:
    limit = limits.limit(slot)
    problems = []
    if not text.strip():
        problems.append(f"{where} {slot} is empty")
    if limit is None:
        return problems
    if len(text) > limit.characters:
        problems.append(f"{where} {slot} has {len(text)} characters, more than {limit.characters}, once its placeholders are filled in: \"{text}\". Cut at least {len(text) - limit.characters + 10} characters")
    if limits.prose_sentences(text) > limit.sentences:
        problems.append(f"{where} {slot} has {limits.prose_sentences(text)} sentences, more than {limit.sentences}")
    return problems


def rendered_slot(template: str, context: PlaceholderContext, slot: str, limits: SlotLimits, where: str) -> tuple[Sentence | None, list[str]]:
    """A slot written as one piece, with no claims, as prose before a decision is."""
    rendered = render(template, context)
    if isinstance(rendered, Refused):
        return None, [f"{where} {slot}: {problem}" for problem in rendered.problems]
    return Sentence(template=template, rendered=rendered, claims=()), slot_problems(slot, rendered, limits, where)


def role_problems(answer: FrameAnswer, family: FamilySpec) -> list[str]:
    """Every required role once, an optional role at most once, and no role the family does not offer."""
    roles = [option.role for option in answer.options]
    offered = {role.key for role in family.option_roles}
    required = [role.key for role in family.option_roles if role.required]
    problems = []
    if len(set(roles)) != len(roles) or not set(roles) <= offered or not set(required) <= set(roles):
        problems.append(f"the options take the roles {roles}; the family needs {required} once each, and offers only {sorted(offered)}")
    return problems


def plain_words(text: str) -> str:
    return " ".join(text.split())


def option_problems(option: FrameOption, hunks: tuple[ChangeHunk, ...], requests: tuple[str, ...]) -> list[str]:
    """A narrower option keeps some but not all hunks, a request quotes a participant's own words before the merge,
    and no other option names either."""
    where = f"the {option.role} option"
    problems = []
    match option.role:
        case "accept_narrower":
            problem = kept_problem(option.hunks, hunks)
            if problem is not None:
                problems.append(f"{where} {problem}")
        case "request":
            quoted = plain_words(option.request)
            if not quoted or not any(quoted in plain_words(text) for text in requests):
                problems.append(f"{where} quotes \"{option.request}\", which no participant's comment before the merge holds word for word")
        case _:
            if option.hunks or option.request:
                problems.append(f"{where} names hunks or a request, which only a narrower option or a request may")
    return problems


def frame_problems(answer: FrameAnswer, family: FamilySpec, shown: dict[tuple[str, str, int], ShownLine], hunks: tuple[ChangeHunk, ...], requests: tuple[str, ...]) -> list[str]:
    problems = role_problems(answer, family)
    for option in answer.options:
        if not option.cites:
            problems.append(f"the {option.role} option cites no shown line")
        problems += resolve_cites(option.cites, shown, f"the {option.role} option")[1]
        problems += option_problems(option, hunks, requests)
    return problems


def bound_sentence(draft: DraftSentence, claims: tuple[Claim, ...], context: PlaceholderContext, limits: SlotLimits, where: str) -> tuple[Sentence | None, list[str]]:
    """One sentence after the decision: rendered, exactly one sentence, and bound to at least one built claim."""
    problems = []
    rendered = render(draft.template, context)
    if isinstance(rendered, Refused):
        return None, [f"{where}: {problem}" for problem in rendered.problems]
    if limits.prose_sentences(rendered) != 1:
        problems.append(f"{where} holds {limits.prose_sentences(rendered)} sentences in one entry; give each sentence its own entry")
    if not draft.claims:
        problems.append(f"{where} is bound to no claim")
    bound = []
    for number in draft.claims:
        if not 1 <= number <= len(claims):
            problems.append(f"{where} names claim {number}, and the claims run from 1 to {len(claims)}")
        else:
            bound.append(claims[number - 1].id)
    return Sentence(template=draft.template, rendered=rendered, claims=tuple(bound)), problems


def bound_slot(drafts: tuple[DraftSentence, ...], slot: str, claims: tuple[Claim, ...], context: PlaceholderContext, limits: SlotLimits, where: str, required: bool) -> tuple[tuple[Sentence, ...], list[str]]:
    sentences: list[Sentence] = []
    problems: list[str] = []
    if not drafts:
        if required:
            problems.append(f"{where} has no {slot}")
        return (), problems
    for index, draft in enumerate(drafts, start=1):
        sentence, found = bound_sentence(draft, claims, context, limits, f"{where} {slot} sentence {index}")
        problems += found
        if sentence is not None:
            sentences.append(sentence)
    if len(sentences) == len(drafts):
        problems += slot_problems(slot, " ".join(sentence.rendered for sentence in sentences), limits, where)
    return tuple(sentences), problems


def quoted_span(first: int, last: int, source: str, claims: tuple[Claim, ...], texts: dict[str, str], episode: Episode, limits: SlotLimits, where: str) -> tuple[EvidenceRef | None, list[str]]:
    """The quote from the first named claim's sentence to the last's, both attributed to the beat's source, with the
    offsets code copies from them."""
    if not (1 <= first <= len(claims) and 1 <= last <= len(claims)):
        return None, [f"{where} quotes claims {first} to {last}, outside 1 to {len(claims)}"]
    opening, closing = claims[first - 1], claims[last - 1]
    for claim in (opening, closing):
        if claim.kind != "attributed_position" or claim.refs[0].version_id != source:
            return None, [f"{where} quotes claim {claims.index(claim) + 1}, which is no sentence of the source this beat quotes"]
    start, end = opening.refs[0].start, closing.refs[0].end
    if end <= start:
        return None, [f"{where} quotes from claim {first} to claim {last}, which run backwards"]
    version = episode.version(source)
    assert version is not None and version.text_sha256 is not None
    span = texts[version.text_sha256][start:end]
    limit = limits.limit("quote")
    if limit is not None and not quote_fits(span, limit, limits):
        return None, [f"{where} quotes claims {first} to {last}, which LiCode counts past {limit.characters} characters or {limit.sentences} sentences, since it ends a sentence at every full stop before a space. Choose a shorter span"]
    return EvidenceRef(version_id=source, start=start, end=end, sha256=sha256_text(span)), []


def first_passing(candidates: tuple[str, ...], slot: str, check: Callable[[str, str], list[str]]) -> str:
    """The first candidate with no problem, or the last when none passes, so the check names what is wrong."""
    assert candidates, f"the frame reply holds no candidate for {slot}"
    for candidate in candidates:
        if not check(slot, candidate):
            return candidate
    return candidates[-1]


def chosen_answer(reply: FrameReply, check: Callable[[str, str], list[str]]) -> FrameAnswer:
    """The reply with the first candidate of every slot that passes the check."""
    options = tuple(
        FrameOption(
            role=option.role,
            label=first_passing(option.labels, f"{option.role}.label", check),
            detail=first_passing(option.details, f"{option.role}.detail", check),
            grounding=option.grounding,
            cites=option.cites,
            hunks=option.hunks,
            request=option.request,
        )
        for option in reply.options
    )
    return FrameAnswer(
        topic=first_passing(reply.topics, "topic", check),
        area=first_passing(reply.areas, "area", check),
        situation=first_passing(reply.situations, "situation", check),
        context=first_passing(reply.contexts, "context", check),
        options=options,
    )
