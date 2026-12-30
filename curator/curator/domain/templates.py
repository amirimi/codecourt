"""Fallback templates (section 9, "Repair"). A sentence refused through both repair rounds takes a template that states
only typed fields of the claim it binds: an event's kind, its subject and its date, or an observed result. A template
writes no number and no name of its own, so it passes the prose gates by construction and is sent to no review."""

from __future__ import annotations

from typing import assert_never

from curator.domain.claims import call_text, member_name
from curator.domain.contracts import Claim, Cut, Episode, HistoryEvent, Observation, Probe
from curator.domain.drafts import DraftSentence
from curator.domain.placeholders import event_labels
from curator.domain.relations import revised_in_review, revising_cut

EVENT_TABS = {"merged": "Merged", "released": "Released", "reported": "Reported", "disclosed": "Disclosed", "reverted": "Reverted", "reviewed": "Reviewed"}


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
    if event.kind == "reviewed":
        return f"A reviewer commented on {{pr:{event.number}}} on {date}."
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
    if slot == "text" and event.kind in ("reported", "reviewed") and quoted is not None and 1 <= quoted <= len(claims) and claims[quoted - 1].kind == "attributed_position":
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
                case "failed" if observation.exception == "Failed" and (observation.detail or "").startswith("DID NOT RAISE"):
                    return f"`{member_name(probe)}` fails because nothing raises what it expects"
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


def first_observed(episode: Episode, claims: tuple[Claim, ...], revision: str) -> tuple[Probe, Observation, int] | None:
    """The first discriminating probe observed at a revision, its observation, and the number of the claim that holds
    it."""
    for probe_id in episode.discriminating:
        probe = next((found for found in episode.probes if found.id == probe_id), None)
        observation = next((item for item in episode.observations if item.probe_id == probe_id and item.revision == revision), None)
        if probe is None or observation is None:
            continue
        claim = next((found for found in claims if found.kind == "observation" and observation.id in found.observations), None)
        if claim is None:
            continue
        number = claim_number(claims, claim.id)
        assert number is not None
        return probe, observation, number
    return None


def observed_template(episode: Episode, claims: tuple[Claim, ...], revision: str | None, opening: str) -> tuple[DraftSentence, ...] | None:
    """An opening clause, then what the first discriminating probe returned at a revision, bound to that observation."""
    if revision is None:
        return None
    found = first_observed(episode, claims, revision)
    if found is None:
        return None
    probe, observation, number = found
    phrase = observed_phrase(probe, observation)
    if phrase is None:
        return None
    return (DraftSentence(template=f"{opening}, {phrase}.", claims=(number,)),)


def shipped_template(episode: Episode, cut: Cut, claims: tuple[Claim, ...]) -> tuple[DraftSentence, ...] | None:
    """The accept response: what shipping returned at the change's head, then what the call returned once the
    consequence's pull request landed, so the gain and the later cost stand together."""
    assert cut.code is not None
    shipped = observed_template(episode, claims, cut.code.reviewed, "Shipping it")
    follower = next((found for found in episode.cuts if found.prerequisite == cut.id and found.code is not None), None)
    if shipped is None or follower is None or follower.code is None:
        return shipped
    if revised_in_review(cut, episode.cuts):
        return revised_template(shipped, first_observed(episode, claims, follower.code.reviewed))
    fix = episode.version(follower.subject)
    later = first_observed(episode, claims, follower.code.reviewed)
    if fix is None or fix.kind != "pull" or later is None:
        return shipped
    probe, observation, number = later
    phrase = later_phrase(probe, observation)
    if phrase is None:
        return shipped
    sentence = shipped[0]
    return (DraftSentence(template=f"{sentence.template.removesuffix('.')}; after {{pr:{fix.native_id}}}, {phrase}.", claims=(*sentence.claims, number)),)


def revised_template(shipped: tuple[DraftSentence, ...], later: tuple[Probe, Observation, int] | None) -> tuple[DraftSentence, ...]:
    """The accept response for a change its review corrected: what shipping it as it stood gave, then what the same
    test gave once the change was revised."""
    if later is None:
        return shipped
    probe, observation, number = later
    phrase = later_phrase(probe, observation)
    if phrase is None:
        return shipped
    sentence = shipped[0]
    return (sentence, DraftSentence(template=f"Once the change was revised, {phrase}.", claims=(number,)))


def request_template(episode: Episode, cut: Cut, claims: tuple[Claim, ...]) -> tuple[DraftSentence, ...] | None:
    """The request response: what the revised change does when the request was met before the merge, else what the code
    before the change did until it was."""
    assert cut.code is not None
    revision = revising_cut(cut, episode.cuts)
    if revision is not None and revision.code is not None:
        return observed_template(episode, claims, revision.code.reviewed, "With the change revised")
    return observed_template(episode, claims, cut.code.teaching_base, "Until the request was met")


def said_by(claim: Claim) -> str:
    """The quoted words of an attributed claim, on one line."""
    return " ".join(claim.text.split(" says: ", 1)[-1].split())


def reported_template(episode: Episode, cut: Cut, claims: tuple[Claim, ...], limit: int) -> tuple[DraftSentence, ...] | None:
    """The keep_existing response from what the change was for: the longest sentence of an issue the change closed that
    keeps the response within its limit, so it reads on its own, since keeping the old code leaves that report
    standing."""
    closed = {relationship.target for relationship in episode.relationships if relationship.kind == "closes" and relationship.source == cut.subject}
    issues = {(version.kind, version.native_id) for version in episode.versions if version.id in closed and version.kind == "issue"}
    for kind, native in sorted(issues):
        opening = f"Keeping the old code leaves issue {native} standing, which said: "
        fitting = [
            claim for claim in claims
            if claim.kind == "attributed_position"
            and any((version := episode.version(ref.version_id)) is not None and (version.kind, version.native_id) == (kind, native) for ref in claim.refs)
            and len(opening) + len(said_by(claim)) + 3 <= limit
        ]
        if fitting:
            claim = max(fitting, key=lambda found: len(said_by(found)))
            number = claim_number(claims, claim.id)
            assert number is not None
            words = said_by(claim).rstrip(".")
            return (DraftSentence(template=f"Keeping the old code leaves {{issue:{native}}} standing, which said: \"{words}.\"", claims=(number,)),)
    return None


def response_template(episode: Episode, cut: Cut, claims: tuple[Claim, ...], role: str, limit: int) -> tuple[DraftSentence, ...] | None:
    """An option's response from what was observed for the code that option stands for, so a templated response still
    states the option's cost: the change's head and the consequence for accept, the report the change closed for
    keep_existing, else its base, the base for a request until it is met or the revised change when it was met before the
    merge, and the partial version for accept_narrower."""
    assert cut.code is not None
    match role:
        case "accept":
            return shipped_template(episode, cut, claims)
        case "keep_existing":
            return reported_template(episode, cut, claims, limit) or observed_template(episode, claims, cut.code.teaching_base, "Keeping the old code")
        case "accept_narrower":
            return observed_template(episode, claims, episode.narrower, "In the narrower version")
        case "request":
            return request_template(episode, cut, claims)
        case _:
            return None


def end_state_template(episode: Episode, claims: tuple[Claim, ...]) -> tuple[DraftSentence, ...] | None:
    """The sentence code ends a journey on, bound to one observation: what the first discriminating probe still returned
    at the newest change to the function for a chain that held, or in the merged version for a change its review
    corrected."""
    if episode.end == "held" and episode.newest is not None:
        return ending_at(episode, claims, episode.newest, "At the newest change to the function")
    merged = next((found for cut in episode.cuts if (found := revising_cut(cut, episode.cuts)) is not None), None)
    if merged is not None and merged.code is not None:
        return ending_at(episode, claims, merged.code.reviewed, "In the merged version")
    return None


def ending_at(episode: Episode, claims: tuple[Claim, ...], revision: str, opening: str) -> tuple[DraftSentence, ...] | None:
    for probe_id in episode.discriminating:
        probe = next((found for found in episode.probes if found.id == probe_id), None)
        observation = next((item for item in episode.observations if item.probe_id == probe_id and item.revision == revision), None)
        if probe is None or observation is None:
            continue
        claim = next((found for found in claims if found.kind == "observation" and observation.id in found.observations), None)
        phrase = later_phrase(probe, observation)
        if claim is None or phrase is None:
            continue
        number = claim_number(claims, claim.id)
        assert number is not None
        return (DraftSentence(template=f"{opening}, {phrase}.", claims=(number,)),)
    return None
