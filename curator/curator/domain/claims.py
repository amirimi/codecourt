"""The claims a sentence after a decision may be bound to, built by code before `reveal` runs (section 9, "After the
decision").

A recorded fact comes from a history event or a relationship in state `explicit` or `corroborated`. An observation
comes from one probe's result at one revision. An attributed position is one sentence of a report, a pull request's
body or the history file's section at a tag, held as an `EvidenceRef` of character offsets into the stored text. An
absence is the `input_untested` query: no call to the target in any test at `reviewed` passes the discriminating
arguments. One interpretation claim exists for the payoff alone. Structural claims are not used by these families.
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Iterator
from typing import assert_never

from pydantic import JsonValue

from curator.domain.contracts import (
    ArtifactVersion,
    Claim,
    Cut,
    Episode,
    EvidenceRef,
    HistoryEvent,
    Observation,
    Probe,
    Relationship,
    StructuralQuery,
    sha256_text,
    short_id,
)
from curator.domain.observed import DECIDING, target_path
from curator.domain.relations import revised_in_review
from curator.domain.release_notes import is_underline, release_section


MAX_SPAN = 320
SENTENCE_BREAK = re.compile(r"(?<=[.?!])(?<!e\.g\.)(?<!i\.e\.)\s+")
HEADING = re.compile(r"^(?:\*\*[^*]+\*\*|\d+\.\d+(?:\.\d+)?\s+\(.*\))$")
BULLET = re.compile(r"^(?:[-*]|\d+\.)\s+")
MARKUP = re.compile(r"^(?:\.\.\s|:[\w -]+:\s)")
CREDIT = re.compile(r"[\s,]+(?:--\s+)?by\s+(?:@|:user:`).*$", re.DOTALL)
EMPTY_PARTS = re.compile(r"\[[^\]]*\]\([^)]*\)|`[^`<]*<[^>]+>`_*|:\w+:`[^`]*`|https?://\S+|\S*/\S*|#\d+")
WORD = re.compile(r"[A-Za-z]{2,}")
FACT_RELATIONSHIPS = ("closes", "references", "corrects", "introduces", "releases", "reverts")
FACT_STATES = ("explicit", "corroborated")


def is_prose_line(line: str, fenced: bool, continuing: bool) -> bool:
    """A line of prose: outside fences, no heading, table or quote marker, and indented only when it continues a
    paragraph, as a wrapped list item does."""
    stripped = line.strip()
    if fenced or not stripped or stripped.startswith(("```", "#", "|", ">", "<!--")):
        return False
    if line.startswith("    ") and not continuing:
        return False
    return MARKUP.match(line) is None and not is_underline(line) and bool(set(stripped) - set("-="))


def paragraphs(text: str, start: int, end: int) -> Iterator[tuple[int, int]]:
    """Prose paragraphs between two offsets, skipping fenced code, headings, tables, indented code and the directives
    and fields of reStructuredText."""
    fenced = False
    offset = start
    block_start: int | None = None
    lines = text[start:end].splitlines(keepends=True)
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("```"):
            fenced = not fenced
        titled = is_underline("".join(lines[index + 1:index + 2]))
        prose = not titled and is_prose_line(line, fenced, block_start is not None)
        if prose and block_start is None:
            block_start = offset
        if not prose and block_start is not None:
            yield block_start, offset
            block_start = None
        if BULLET.match(stripped) and block_start is not None and block_start != offset:
            yield block_start, offset
            block_start = offset
        offset += len(line)
    if block_start is not None:
        yield block_start, offset


def sentences(text: str, start: int, end: int) -> Iterator[tuple[int, int]]:
    cursor = start
    pieces = SENTENCE_BREAK.split(text[start:end])
    for piece in pieces:
        found = text.find(piece, cursor)
        yield found, found + len(piece)
        cursor = found + len(piece)


def trimmed(text: str, start: int, end: int) -> tuple[int, int]:
    span = text[start:end]
    bullet = BULLET.match(span.lstrip())
    lead = len(span) - len(span.lstrip())
    if bullet is not None:
        lead += bullet.end()
    return start + lead, end - (len(span) - len(span.rstrip()))


def segments(text: str, start: int, end: int) -> tuple[tuple[int, int], ...]:
    """The sentences of a text's prose between two offsets, each as character offsets, none longer than a quote."""
    found = []
    for block_start, block_end in paragraphs(text, start, end):
        for sentence_start, sentence_end in sentences(text, block_start, block_end):
            left, right = trimmed(text, sentence_start, sentence_end)
            if 3 <= right - left <= MAX_SPAN and HEADING.match(text[left:right]) is None:
                found.append((left, right))
    return tuple(found)


def credited(text: str, left: int, right: int) -> int:
    """The end of a sentence before the credit a changelog closes it with, such as `by @name in [#1](...)`."""
    found = CREDIT.search(text[left:right])
    if found is None:
        return right
    return left + found.start()


def release_segments(text: str, start: int, end: int) -> tuple[tuple[int, int], ...]:
    """The sentences of a release's section, each without the credit that closes it."""
    found = []
    for left, right in segments(text, start, end):
        trimmed = credited(text, left, right)
        if trimmed - left >= 3:
            found.append((left, trimmed))
    return tuple(found)


def names_someone(sentence: str) -> bool:
    """A sentence that names a person by a GitHub handle or a changelog's user role."""
    return "@" in sentence or ":user:`" in sentence


def says_nothing(sentence: str) -> bool:
    """A sentence of links, numbers, references and paths alone, which tells a reader nothing of the change."""
    remaining = EMPTY_PARTS.sub(" ", sentence)
    return not WORD.search(remaining)


def version_label(version: ArtifactVersion) -> str:
    match version.kind:
        case "pull":
            return f"pull request {version.native_id}"
        case "issue":
            return f"issue {version.native_id}"
        case "commit":
            return f"commit {version.native_id[:8]}"
        case _:
            return version.native_id


def subject_label(episode: Episode, version_id: str) -> str:
    version = episode.version(version_id)
    if version is None:
        return version_id
    return version_label(version)


def told_kind(episode: Episode, event: HistoryEvent) -> str:
    """The words an event is told by. A report that is a pull request's own description was opened, since nobody
    reports a pull request. A later link of the chain says what it did to the link before it, so a change that only
    altered the behaviour again is never told as a fix."""
    link = next((found for found in episode.chain if found.event == event.id), None)
    if link is not None:
        match link.trajectory:
            case "fixed":
                return f"{event.kind}, fixing the behaviour the change before it left"
            case "reverted":
                return "reverted the change before it"
            case "changed_again":
                return f"{event.kind}, changing that behaviour again without fixing anything"
            case other:
                assert_never(other)
    version = episode.version(event.subject)
    if event.kind == "reported" and version is not None and version.kind == "pull":
        return "opened"
    return event.kind


def event_text(episode: Episode, event: HistoryEvent) -> str:
    what = subject_label(episode, event.subject)
    if event.release is not None:
        what = f"release {event.release}"
    return f"Event {told_kind(episode, event)}: {what}, at {event.at.isoformat()} ({event.at_basis})."


def event_claim(episode: Episode, event: HistoryEvent) -> Claim:
    return Claim(
        id=short_id("claim", "event", event.id),
        kind="recorded_fact",
        text=event_text(episode, event),
        refs=(),
        observations=(),
        event=event.id,
        query=None,
        available_by=event.at,
    )


def relationship_claim(episode: Episode, relationship: Relationship) -> Claim:
    text = (
        f"{subject_label(episode, relationship.source)} {relationship.kind} {subject_label(episode, relationship.target)}"
        f" ({relationship.state}, by {relationship.method})."
    )
    return Claim(
        id=short_id("claim", "relationship", relationship.source, relationship.target, relationship.kind),
        kind="recorded_fact",
        text=text,
        refs=(),
        observations=(),
        event=None,
        query=None,
        available_by=None,
    )


def member_name(probe: Probe) -> str:
    return probe.target.split("::")[-1].split(".")[-1]


def call_text(probe: Probe) -> str:
    arguments = ", ".join(json.dumps(argument) for argument in probe.args)
    return f"{member_name(probe)}({arguments})"


def result_text(probe: Probe, observation: Observation) -> str:
    match observation.outcome:
        case "raised":
            return f"raised {observation.exception}"
        case _:
            value = json.dumps(observation.value)
            if probe.read == "return":
                return f"returned {value}"
            return f"gave {value} for `{probe.read}` after the call"


def revision_label(episode: Episode, revision: str) -> str:
    """A revision named by its place in the episode, so prose never needs its hash."""
    for cut in episode.cuts:
        if cut.code is None:
            continue
        if revision == cut.code.reviewed and revised_in_review(cut, episode.cuts):
            return f"the commit of {subject_label(episode, cut.subject)} the reviewer saw"
        if revision == cut.code.reviewed:
            return f"the head of {subject_label(episode, cut.subject)} as merged"
        if revision == cut.code.base:
            return f"the base of {subject_label(episode, cut.subject)}"
    if revision == episode.newest:
        return "the newest change to the function"
    if revision == episode.narrower:
        return "the narrower version"
    return f"commit {revision[:8]}"


def test_label(episode: Episode) -> str:
    """Whose test a test probe is: the revised change's own, or the later correction's."""
    if any(revised_in_review(cut, episode.cuts) for cut in episode.cuts):
        return "the merged version's test"
    return "the correction's test"


def test_result_text(observation: Observation) -> str:
    match observation.outcome:
        case "passed":
            return "passed"
        case "failed" if observation.exception is None:
            return ": ".join(part for part in ("failed", observation.detail) if part)
        case "failed" if observation.detail is not None:
            return f"failed with {observation.exception}: {observation.detail}"
        case _:
            return f"{observation.outcome} with {observation.exception}"


def observation_text(episode: Episode, probe: Probe, observation: Observation) -> str:
    where = revision_label(episode, observation.revision)
    match probe.tier:
        case "harness":
            lines = ", ".join(str(line) for line in observation.lines)
            return f"At {where}, {call_text(probe)} {result_text(probe, observation)}; lines {lines} of {target_path(probe)} ran."
        case "tests":
            return f"At {where}, {test_label(episode)} `{member_name(probe)}` {test_result_text(observation)}."
        case other:
            assert_never(other)


def observation_refs(probe: Probe) -> tuple[EvidenceRef, ...]:
    """A test observation rests on the test's own lines as well, so a sentence may say what the test passes in."""
    if probe.tier == "tests" and probe.origin_ref is not None:
        return (probe.origin_ref,)
    return ()


def observation_claim(episode: Episode, probe: Probe, observation: Observation) -> Claim:
    return Claim(
        id=short_id("claim", "observation", observation.id),
        kind="observation",
        text=observation_text(episode, probe, observation),
        refs=observation_refs(probe),
        observations=(observation.id,),
        event=None,
        query=None,
        available_by=None,
    )


def observation_claims(episode: Episode, cut: Cut) -> list[Claim]:
    """Every result of a discriminating probe, and every other probe's result at the reviewed revision."""
    assert cut.code is not None
    discriminating = episode.discriminating
    probes = {probe.id: probe for probe in episode.probes}
    found = []
    for observation in sorted(episode.observations, key=lambda entry: (entry.probe_id not in discriminating, entry.probe_id, entry.revision)):
        if observation.outcome not in DECIDING or observation.probe_id not in probes:
            continue
        if observation.probe_id in discriminating or observation.revision == cut.code.reviewed:
            found.append(observation_claim(episode, probes[observation.probe_id], observation))
    return found


def release_of(episode: Episode, version_id: str) -> str | None:
    return next((event.release for event in episode.events if event.kind == "released" and event.subject == version_id), None)


def attributed_claims(episode: Episode, source: ArtifactVersion, texts: dict[str, str]) -> list[Claim]:
    if source.text_sha256 is None or source.text_sha256 not in texts:
        return []
    text = texts[source.text_sha256]
    start, end = 0, len(text)
    spans = segments
    tag = release_of(episode, source.id)
    if tag is not None:
        spans = release_segments
        section = release_section(text, tag)
        assert section is not None, f"assembly quotes {source.native_id} only with a section for {tag}"
        start, end = section.body, section.end
    found = []
    for left, right in spans(text, start, end):
        span = text[left:right]
        found.append(Claim(
            id=short_id("claim", "attributed", source.id, str(left), str(right)),
            kind="attributed_position",
            text=f"{version_label(source)} says: {span}",
            refs=(EvidenceRef(version_id=source.id, start=left, end=right, sha256=sha256_text(span)),),
            observations=(),
            event=None,
            query=None,
            available_by=source.available_by,
        ))
    return found


def literal(node: ast.expr) -> JsonValue | None:
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError, TypeError):
        return None


def calls_member(function: ast.AST, member: str) -> list[ast.Call]:
    found = []
    for node in ast.walk(function):
        if not isinstance(node, ast.Call):
            continue
        match node.func:
            case ast.Name(id=name) | ast.Attribute(attr=name) if name == member:
                found.append(node)
            case _:
                pass
    return found


def table_names(node: ast.expr) -> list[str] | None:
    """A parametrize table's argument names, written as one comma-separated string or as a list of strings."""
    names = literal(node)
    if isinstance(names, str):
        return [name.strip() for name in names.split(",") if name.strip()]
    if isinstance(names, (list, tuple)) and all(isinstance(name, str) for name in names):
        return [str(name) for name in names]
    return None


def table_bindings(function: ast.FunctionDef | ast.AsyncFunctionDef) -> list[dict[str, JsonValue]]:
    """Each row of each parametrize table on a test, as the values its argument names take."""
    bindings: list[dict[str, JsonValue]] = []
    for decorator in function.decorator_list:
        if not isinstance(decorator, ast.Call) or len(decorator.args) < 2:
            continue
        names = table_names(decorator.args[0])
        table = literal(decorator.args[1])
        if names is None or not isinstance(table, (list, tuple)):
            continue
        for row in table:
            values: list[JsonValue] = [row]
            if len(names) > 1 and isinstance(row, (list, tuple)):
                values = list(row)
            if len(values) == len(names):
                bindings.append(dict(zip(names, values, strict=True)))
    return bindings


def call_arguments(call: ast.Call, binding: dict[str, JsonValue]) -> list[JsonValue] | None:
    """A call's positional arguments, each a literal or a name a table row binds, or None when one is neither."""
    found: list[JsonValue] = []
    for argument in call.args:
        if isinstance(argument, ast.Name) and argument.id in binding:
            found.append(binding[argument.id])
            continue
        value = literal(argument)
        if value is None and not (isinstance(argument, ast.Constant) and argument.value is None):
            return None
        found.append(value)
    return found


def normalised(value: JsonValue) -> JsonValue:
    if isinstance(value, tuple):
        return [normalised(item) for item in value]
    if isinstance(value, list):
        return [normalised(item) for item in value]
    return value


def passes_arguments(source: str, member: str, arguments: list[list[JsonValue]]) -> bool:
    """Whether any test calls the member with one of the argument lists, written as literals or taken from the rows of
    a parametrize table by the names the call uses."""
    wanted = [normalised(argument) for argument in arguments]
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        calls = calls_member(node, member)
        bindings = [{}, *table_bindings(node)]
        for call in calls:
            for binding in bindings:
                found = call_arguments(call, binding)
                if found is not None and normalised(found) in wanted:
                    return True
    return False


def absence_claim(episode: Episode, cut: Cut, tests: dict[str, str]) -> Claim | None:
    """The `input_untested` absence: no test at `reviewed` passes a discriminating probe's arguments to its target."""
    assert cut.code is not None
    if not tests:
        return None
    probes = [probe for probe in episode.probes if probe.id in episode.discriminating and probe.tier == "harness"]
    if not probes:
        return None
    member = member_name(probes[0])
    arguments = [list(probe.args) for probe in probes]
    found = any(passes_arguments(source, member, arguments) for source in tests.values())
    if found:
        return None
    query = StructuralQuery(
        pattern=f"a call to {member} with the arguments of any of {json.dumps(arguments)}",
        paths=tuple(sorted(tests)),
        revision=cut.code.reviewed,
        found=False,
    )
    return Claim(
        id=short_id("claim", "absence", cut.id, member),
        kind="absence",
        text=f"No test in {', '.join(sorted(tests))} at {cut.code.reviewed[:8]} calls {member} with a discriminating probe's arguments.",
        refs=(),
        observations=(),
        event=None,
        query=query,
        available_by=None,
    )


def interpretation_claim(cut: Cut) -> Claim:
    return Claim(
        id=short_id("claim", "interpretation", cut.id),
        kind="interpretation",
        text="The lesson the journey draws from its central claim. Allowed only in the payoff.",
        refs=(),
        observations=(),
        event=None,
        query=None,
        available_by=None,
    )


def build_claims(episode: Episode, cut: Cut, sources: tuple[str, ...], texts: dict[str, str], tests: dict[str, str]) -> tuple[Claim, ...]:
    """Every claim a plan for this cut may bind: events and relationships, observations, the sentences of each quoted
    source and of each issue the change closes, the absence when the input was untested, and the payoff's interpretation."""
    claims: list[Claim] = [event_claim(episode, event) for event in sorted(episode.events, key=lambda event: (event.at, event.id))]
    claims += [
        relationship_claim(episode, relationship) for relationship in episode.relationships
        if relationship.kind in FACT_RELATIONSHIPS and relationship.state in FACT_STATES
    ]
    claims += observation_claims(episode, cut)
    closed = tuple(relationship.target for relationship in episode.relationships if relationship.kind == "closes" and relationship.source == cut.subject)
    for source_id in dict.fromkeys((*sources, *closed)):
        source = episode.version(source_id)
        if source is not None:
            claims += attributed_claims(episode, source, texts)
    absence = absence_claim(episode, cut, tests)
    if absence is not None:
        claims.append(absence)
    claims.append(interpretation_claim(cut))
    return tuple(claims)


def central_claim(episode: Episode, cut: Cut, claims: tuple[Claim, ...]) -> str | None:
    """The observation the journey exists to show: the first discriminating probe's result at the reviewed revision."""
    assert cut.code is not None
    if not episode.discriminating:
        return None
    probe_id = episode.discriminating[0]
    observation = next((entry for entry in episode.observations if entry.probe_id == probe_id and entry.revision == cut.code.reviewed), None)
    if observation is None:
        return None
    claim_id = short_id("claim", "observation", observation.id)
    if any(claim.id == claim_id for claim in claims):
        return claim_id
    return None
