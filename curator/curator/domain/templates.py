"""Fallback templates (section 9, "Repair"). A sentence refused through both repair rounds takes a template that states
only typed fields of the claim it binds: an event's kind, its subject and its date, or an observed result. A template
writes no number and no name of its own, so it passes the prose gates by construction and is sent to no review."""

from __future__ import annotations

import re
from typing import assert_never

from curator.domain.claims import call_text, member_name
from curator.domain.contracts import Claim, Cut, Episode, HistoryEvent, Observation, Probe
from curator.domain.drafts import DraftSentence
from curator.domain.prose import event_labels

BARE_REFERENCE = re.compile(r"#\d")
EVENT_TABS = {"merged": "Merged", "released": "Released", "reported": "Reported", "disclosed": "Disclosed", "reverted": "Reverted"}


def claim_number(claims: tuple[Claim, ...], claim_id: str) -> int | None:
    return next((index for index, claim in enumerate(claims, start=1) if claim.id == claim_id), None)


def event_number(claims: tuple[Claim, ...], event: HistoryEvent) -> int | None:
    return next((index for index, claim in enumerate(claims, start=1) if claim.kind == "recorded_fact" and claim.event == event.id), None)


def subject_placeholder(episode: Episode, event: HistoryEvent) -> str | None:
    """The placeholder that names what an event happened to, when its kind has one."""
    version = episode.version(event.subject)
    if version is None:
        return None
    match version.kind:
        case "pull":
            return f"{{pr:{version.native_id}}}"
        case "issue":
            return f"{{issue:{version.native_id}}}"
        case "advisory":
            advisories = sorted(found.native_id for found in episode.versions if found.kind == "advisory")
            return f"{{advisory:A{advisories.index(version.native_id) + 1}}}"
        case _:
            return None


def event_sentence(episode: Episode, event: HistoryEvent) -> str | None:
    """One sentence a reveal or after beat's text falls back to: what happened, to what, on which date."""
    label = next(found for found, event_id in event_labels(episode).items() if event_id == event.id)
    date = f"{{date:{label}}}"
    if event.kind == "released" and event.release is not None:
        return f"{{release:{event.release}}} shipped it on {date}."
    subject = subject_placeholder(episode, event)
    if subject is None:
        return None
    match event.kind:
        case "merged":
            return f"{subject} was merged on {date}."
        case "reported":
            return f"{subject} was opened on {date}."
        case "disclosed":
            return f"{subject} was published on {date}."
        case "reverted":
            return f"{subject} reverted the change on {date}."
        case _:
            return None


def event_heading(episode: Episode, event: HistoryEvent, slot: str) -> str | None:
    """A beat's tab or title: the event's kind, with its release or its date."""
    kind = EVENT_TABS.get(event.kind)
    if kind is None:
        return None
    label = next(found for found, event_id in event_labels(episode).items() if event_id == event.id)
    if slot == "tab":
        return kind
    if event.kind == "released" and event.release is not None:
        return f"Released in {{release:{event.release}}}"
    return f"{kind} on {{date:{label}}}"


def beat_template(episode: Episode, event: HistoryEvent, claims: tuple[Claim, ...], slot: str, quoted: int | None) -> tuple[DraftSentence, ...] | None:
    """A reveal or after beat's tab, title or text from its event alone, or None when the event has no template. A
    report beat's text also binds the claim its quote opens with, because the quote says what the report describes
    and E6 asks that the beat bind it."""
    number = event_number(claims, event)
    if number is None:
        return None
    bound: tuple[int, ...] = (number,)
    if slot == "text" and event.kind == "reported" and quoted is not None and 1 <= quoted <= len(claims) and claims[quoted - 1].kind == "attributed_position":
        bound = (number, quoted)
    match slot:
        case "text":
            text = event_sentence(episode, event)
        case "tab" | "title":
            text = event_heading(episode, event, slot)
        case _:
            return None
    if text is None:
        return None
    return (DraftSentence(template=text, claims=bound),)


def observed_phrase(probe: Probe, observation: Observation) -> str | None:
    match probe.tier:
        case "tests":
            match observation.outcome:
                case "passed":
                    return f"`{member_name(probe)}` passes"
                case "failed" | "errored" if observation.exception is not None:
                    return f"`{member_name(probe)}` fails with `{observation.exception}`"
                case "failed" | "errored":
                    return f"`{member_name(probe)}` fails"
                case _:
                    return None
        case "harness":
            match observation.outcome:
                case "raised":
                    return f"`{call_text(probe)}` raises `{observation.exception}`"
                case "value" if probe.read == "return":
                    return f"`{call_text(probe)}` returns `{observation.value}`"
                case _:
                    return None
        case other:
            assert_never(other)


def keep_existing_template(episode: Episode, cut: Cut, claims: tuple[Claim, ...]) -> tuple[DraftSentence, ...] | None:
    """The keep_existing response from the first discriminating probe's result on the code before the change."""
    assert cut.code is not None
    for probe_id in episode.discriminating:
        probe = next((found for found in episode.probes if found.id == probe_id), None)
        observation = next((item for item in episode.observations if item.probe_id == probe_id and item.revision == cut.code.teaching_base), None)
        if probe is None or observation is None:
            continue
        claim = next((found for found in claims if found.kind == "observation" and observation.id in found.observations), None)
        phrase = observed_phrase(probe, observation)
        if claim is None or phrase is None:
            continue
        number = claim_number(claims, claim.id)
        assert number is not None
        return (DraftSentence(template=f"Before the change, {phrase}.", claims=(number,)),)
    return None


def later_phrase(probe: Probe, observation: Observation) -> str | None:
    """The result after the consequence in plain words, since the call itself may stand in no shown code."""
    match observation.outcome:
        case "value" if probe.tier == "harness" and probe.read == "return":
            return f"the same call returned {observation.value}"
        case "raised" if probe.tier == "harness":
            return f"the same call raised {observation.exception}"
        case "passed" if probe.tier == "tests":
            return "the same test passed"
        case "failed" if probe.tier == "tests":
            return "the same test failed"
        case _:
            return None


def later_template(episode: Episode, cut: Cut, claims: tuple[Claim, ...]) -> tuple[DraftSentence, ...] | None:
    """A response from the first discriminating probe's result where the consequence changed it, so the fallback
    states what history later observed and never a merge date alone (R1)."""
    follower = next((found for found in episode.cuts if found.prerequisite == cut.id and found.code is not None), None)
    if follower is None or follower.code is None:
        return None
    for probe_id in episode.discriminating:
        probe = next((found for found in episode.probes if found.id == probe_id), None)
        observation = next((item for item in episode.observations if item.probe_id == probe_id and item.revision == follower.code.reviewed), None)
        if probe is None or observation is None:
            continue
        claim = next((found for found in claims if found.kind == "observation" and observation.id in found.observations), None)
        phrase = later_phrase(probe, observation)
        if claim is None or phrase is None:
            continue
        number = claim_number(claims, claim.id)
        assert number is not None
        return (DraftSentence(template=f"After a later change, {phrase}.", claims=(number,)),)
    return None


def absence_template(claims: tuple[Claim, ...]) -> tuple[DraftSentence, ...] | None:
    """The defer response from the absence the claims hold, the one kind of observed evidence its role may bind."""
    claim = next((found for found in claims if found.kind == "absence"), None)
    if claim is None:
        return None
    number = claim_number(claims, claim.id)
    assert number is not None
    return (DraftSentence(template="No test at the reviewed revision passes the inputs this change was probed with.", claims=(number,)),)


def said_by(claim: Claim) -> str:
    """The quoted words of an attributed claim, on one line."""
    return " ".join(claim.text.split(" says: ", 1)[-1].split())


def quoted_template(episode: Episode, cut: Cut, claims: tuple[Claim, ...], limit: int) -> tuple[DraftSentence, ...] | None:
    """The defer response with no absence to bind: waiting would have held the change, then the shortest sentence the
    consequence's own description says that keeps the response within its limit. The gates accept its numbers and
    code spans because the bound claim holds them, so only a bare `#1271` reference, which prose writes as a
    placeholder, rules a sentence out."""
    follower = next((found for found in episode.cuts if found.prerequisite == cut.id), None)
    fix = None
    if follower is not None:
        fix = episode.version(follower.subject)
    if fix is None or fix.kind != "pull":
        return None
    opening = f"Waiting would have held the change; pull request {fix.native_id} later said: "
    fitting = [
        claim for claim in claims
        if claim.kind == "attributed_position"
        and any((version := episode.version(ref.version_id)) is not None and (version.kind, version.native_id) == (fix.kind, fix.native_id) for ref in claim.refs)
        and BARE_REFERENCE.search(said_by(claim)) is None
        and len(opening) + len(said_by(claim)) + 3 <= limit
    ]
    if not fitting:
        return None
    claim = min(fitting, key=lambda found: len(said_by(found)))
    number = claim_number(claims, claim.id)
    assert number is not None
    words = said_by(claim).rstrip(".")
    return (DraftSentence(template=f"Waiting would have held the change; {{pr:{fix.native_id}}} later said: \"{words}.\"", claims=(number,)),)


def response_template(episode: Episode, cut: Cut, claims: tuple[Claim, ...], role: str, limit: int) -> tuple[DraftSentence, ...] | None:
    """An option's response from what the table observed: for defer the absence its role may bind, or with none a
    sentence the consequence's description says, for keep_existing
    the result before the change when the probed code existed then, and otherwise the result after the consequence."""
    if role == "defer":
        return absence_template(claims) or quoted_template(episode, cut, claims, limit)
    if role == "keep_existing":
        observed = keep_existing_template(episode, cut, claims)
        if observed is not None:
            return observed
    return later_template(episode, cut, claims)


def end_state_template(episode: Episode, claims: tuple[Claim, ...]) -> tuple[DraftSentence, ...] | None:
    """The sentence a chain that held ends on: what the first discriminating probe still returned at the newest change
    to the function, bound to that observation."""
    if episode.end != "held" or episode.newest is None:
        return None
    for probe_id in episode.discriminating:
        probe = next((found for found in episode.probes if found.id == probe_id), None)
        observation = next((item for item in episode.observations if item.probe_id == probe_id and item.revision == episode.newest), None)
        if probe is None or observation is None:
            continue
        claim = next((found for found in claims if found.kind == "observation" and observation.id in found.observations), None)
        phrase = later_phrase(probe, observation)
        if claim is None or phrase is None:
            continue
        number = claim_number(claims, claim.id)
        assert number is not None
        return (DraftSentence(template=f"At the newest change to the function, {phrase}.", claims=(number,)),)
    return None
