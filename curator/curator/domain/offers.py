"""Which optional options a decision offers, decided by code from what participants wrote (section 9, "The options").

Code reads only the reviews and comments the cut admits, so a remark made after the decision point never creates an
option, and it reads no family, trajectory or later change, so the same evidence gives the same options in every
family. A participant is anyone but the pull request's author who is no bot.

`request` needs an engineering question still open at the cut that the evidence can inform: a review comment with a
demand marker, anchored to a line of the change that still stood at the reviewed revision, which a discriminating
probe ran there. A review or comment with no line is history alone. `accept_narrower` needs a sentence in the review
thread with a narrowing marker, and then hunks code judges through the change's entry points.
"""

from __future__ import annotations

import re

from curator.domain.contracts import ArtifactVersion, Cut, Episode, FamilySpec, Frozen
from curator.domain.observed import target_path

THREAD_KINDS = ("review", "review_comment")
DEMAND_MARKERS = ("should", "please", "could you", "can you", "would you mind", "would you", "we want", "need to", "needs to", "must")
NARROWING_MARKERS = ("for this patch", "focus on", "split", "separate pull request", "separate pr", "follow-up", "follow up", "out of scope", "for now")
QUOTE_CHARACTERS = 200
QUOTE_WORDS = 4
FENCE = re.compile(r"```.*?```", re.DOTALL)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
LIST_MARK = re.compile(r"^(?:[-*+]|\d+[.)])\s+")


class Anchor(Frozen):
    """Where a review comment sits in the change: its file, and its line at the pull request's head, or None when the
    code it was written on changed before the merge."""

    path: str
    line: int | None


class Remark(Frozen):
    """One participant's sentence, with the version that holds it."""

    version: str
    sentence: str


class Offer(Frozen):
    """The roles a decision offers before hunks are found: every required role, `request` with the sentence it quotes,
    and the proposal a narrower option would rest on."""

    required: tuple[str, ...]
    request: Remark | None
    proposal: Remark | None


def marker_pattern(markers: tuple[str, ...]) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(re.escape(marker) for marker in markers) + r")\b", re.IGNORECASE)


DEMAND = marker_pattern(DEMAND_MARKERS)
NARROWING = marker_pattern(NARROWING_MARKERS)


def participant(version: ArtifactVersion, author: str | None) -> bool:
    if version.author is None or version.author == author or version.agent == "platform_agent":
        return False
    return not version.author.endswith("[bot]")


def sentences(text: str) -> list[str]:
    """The sentences of a remark's own words: no fenced code, no line quoting someone else, no list marker."""
    found = []
    for paragraph in FENCE.sub("\n", text).split("\n"):
        line = paragraph.strip()
        if not line or line.startswith(">"):
            continue
        line = LIST_MARK.sub("", line)
        found.extend(part.strip() for part in SENTENCE_END.split(line) if part.strip())
    return found


def quotable(sentence: str) -> bool:
    return len(sentence) <= QUOTE_CHARACTERS and len(sentence.split()) >= QUOTE_WORDS


def admitted_remarks(episode: Episode, cut: Cut, texts: dict[str, str], kinds: tuple[str, ...]) -> list[tuple[ArtifactVersion, str]]:
    """The participants' remarks the cut admits, oldest first."""
    pull = episode.version(cut.subject)
    author = None
    if pull is not None:
        author = pull.author
    found = []
    for version_id in cut.admitted:
        version = episode.version(version_id)
        if version is None or version.kind not in kinds or version.text_sha256 not in texts or not participant(version, author):
            continue
        found.append(version)
    ordered = sorted(found, key=lambda version: (version.created_at or version.fetched_at, version.id))
    return [(version, texts[version.text_sha256 or ""]) for version in ordered]


def executed_lines(episode: Episode, cut: Cut) -> frozenset[tuple[str, int]]:
    """Each file and line a discriminating probe ran at the reviewed revision."""
    if cut.code is None:
        return frozenset()
    probes = {probe.id: probe for probe in episode.probes if probe.id in episode.discriminating}
    return frozenset(
        (target_path(probes[observation.probe_id]), line)
        for observation in episode.observations
        if observation.probe_id in probes and observation.revision == cut.code.reviewed
        for line in observation.lines
    )


def open_questions(remarks: list[tuple[ArtifactVersion, str]], anchors: dict[str, Anchor], ran: frozenset[tuple[str, int]]) -> list[tuple[ArtifactVersion, str]]:
    """The review comments whose line still stood at the reviewed revision and was run by a discriminating probe."""
    found = []
    for version, text in remarks:
        anchor = anchors.get(version.id)
        if anchor is not None and anchor.line is not None and (anchor.path, anchor.line) in ran:
            found.append((version, text))
    return found


def first_marked(remarks: list[tuple[ArtifactVersion, str]], pattern: re.Pattern[str]) -> Remark | None:
    for version, text in remarks:
        for sentence in sentences(text):
            if quotable(sentence) and pattern.search(sentence):
                return Remark(version=version.id, sentence=sentence)
    return None


def offer(family: FamilySpec, episode: Episode, cut: Cut, texts: dict[str, str], anchors: dict[str, Anchor]) -> Offer:
    """What the evidence the cut admits offers, among the roles the family leaves optional. A role a family requires
    rests on no remark."""
    roles = {role.key for role in family.option_roles if not role.required}
    request = None
    if "request" in roles:
        anchored = admitted_remarks(episode, cut, texts, ("review_comment",))
        request = first_marked(open_questions(anchored, anchors, executed_lines(episode, cut)), DEMAND)
    proposal = None
    if "accept_narrower" in roles:
        proposal = first_marked(admitted_remarks(episode, cut, texts, THREAD_KINDS), NARROWING)
    required = tuple(role.key for role in family.option_roles if role.required)
    return Offer(required=required, request=request, proposal=proposal)
