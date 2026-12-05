"""The options code decides before anything is written: the required roles, a request when a participant's demand is
still open at the cut and a probe ran the line it concerns, and a narrower option when a participant proposed one and
some proper subset of the change's hunks behaves, through the change's entry points, unlike both the code before the
change and the full change.
"""

from __future__ import annotations

import json
from itertools import combinations

from curator.domain.change_hunks import parses, partial_texts
from curator.domain.contracts import Frozen, Observation, Probe, sha256_text
from curator.domain.offers import Offer
from curator.services.briefs import Material
from curator.services.compose.session import Composer, Decided


MAX_PARTIALS = 15


def partial_label(texts: dict[str, str]) -> str:
    return f"partial:{sha256_text(json.dumps(texts, sort_keys=True))[:16]}"


def same_result(found: Observation, wanted: Observation) -> bool:
    return (found.outcome, found.value, found.exception) == (wanted.outcome, wanted.value, wanted.exception)


class EntryPoint(Frozen):
    """A discriminating probe that reaches the code through something that stood before the change, with what it gave
    before the change and with the whole change."""

    probe: Probe
    before: Observation
    after: Observation


def entry_points(material: Material) -> tuple[EntryPoint, ...]:
    """The discriminating probes observed both before the change, where their target was present, and at its head. A
    probe whose target the change itself introduced calls a helper no caller reached, so it judges no partial version."""
    code = material.cut.code
    if code is None:
        return ()
    found = []
    for probe in material.episode.probes:
        if probe.id not in material.episode.discriminating:
            continue
        before = next((item for item in material.episode.observations if item.probe_id == probe.id and item.revision == code.base), None)
        after = next((item for item in material.episode.observations if item.probe_id == probe.id and item.revision == code.reviewed), None)
        if before is not None and after is not None and before.outcome != "absent":
            found.append(EntryPoint(probe=probe, before=before, after=after))
    return tuple(found)


def distinct(points: tuple[EntryPoint, ...], found: tuple[Observation, ...]) -> bool:
    """Whether a partial version gives the whole change's result where that differs from the code before it on some
    input, and differs from the whole change on another, so it is neither alternative under another name."""
    given = {observation.probe_id: observation for observation in found}
    fixes = any(point.probe.id in given and same_result(given[point.probe.id], point.after) and not same_result(point.after, point.before) for point in points)
    leaves = any(point.probe.id in given and not same_result(given[point.probe.id], point.after) for point in points)
    return fixes and leaves


def kept_hunks(material: Material, composer: Composer) -> tuple[int, ...]:
    """The smallest proper subset of the change's hunks, first in number order, whose partial version parses and is
    distinct through the change's entry points. None is tried past `MAX_PARTIALS` partial versions, a change with no
    entry point keeps nothing, and none found keeps nothing."""
    code = material.cut.code
    points = entry_points(material)
    if code is None or not points:
        return ()
    probes = tuple(point.probe for point in points)
    numbers = [hunk.number for hunk in material.hunks]
    tried = 0
    for size in range(1, len(numbers)):
        for kept in combinations(numbers, size):
            texts = partial_texts(material.bases, material.hunks, kept)
            if not all(parses(path, text) for path, text in texts.items()):
                continue
            if tried == MAX_PARTIALS:
                return ()
            tried += 1
            if distinct(points, composer.partials.observe(probes, code.base, texts, partial_label(texts))):
                return kept
    return ()


def decide(material: Material, composer: Composer, offered: Offer) -> Decided:
    """The roles the decision offers, in the family's order: each required role, a narrower option when a participant
    proposed one and code finds hunks for it, and a request when a participant's demand is still open."""
    hunks: tuple[int, ...] = ()
    if offered.proposal is not None:
        hunks = kept_hunks(material, composer)
    wanted = set(offered.required)
    if hunks:
        wanted.add("accept_narrower")
    if offered.request is not None:
        wanted.add("request")
    roles = tuple(role.key for role in material.family.option_roles if role.key in wanted)
    return Decided(roles=roles, hunks=hunks, request=offered.request)


def narrowed(material: Material, composer: Composer, hunks: tuple[int, ...]) -> tuple[Material, tuple[Observation, ...]]:
    """The material with the narrower option's partial version run on the discriminating probes, when there is one."""
    code = material.cut.code
    if not hunks or code is None:
        return material, ()
    texts = partial_texts(material.bases, material.hunks, hunks)
    label = partial_label(texts)
    probes = tuple(probe for probe in material.episode.probes if probe.id in material.episode.discriminating)
    found = composer.partials.observe(probes, code.base, texts, label)
    episode = material.episode.model_copy(update={"observations": (*material.episode.observations, *found), "narrower": label})
    return material.model_copy(update={"episode": episode}), found
