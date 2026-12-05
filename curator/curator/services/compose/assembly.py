"""The journey plan assembled from the skeleton's beats and what `frame` and `reveal` kept, with each quote as an
exhibit of its beat.
"""

from __future__ import annotations

from curator.domain.contracts import Beat, Decision, EvidenceRef, Exhibit, JourneyPlan, short_id
from curator.domain.plan import Skeleton
from curator.services.briefs import Material
from curator.services.compose.session import Framed, Revealed


def quote_exhibit(material: Material, beat_id: str, ref: EvidenceRef) -> Exhibit:
    version = material.episode.version(ref.version_id)
    assert version is not None
    return Exhibit(id=short_id("exhibit", ref.sha256, beat_id), kind="quote", ref=ref.sha256, disclose="after_decision", available_by=version.available_by)


def plan_beats(skeleton: Skeleton, framed: Framed, revealed: Revealed, quote_ids: dict[str, str]) -> tuple[Beat, ...]:
    beats = []
    for beat in skeleton.beats:
        match beat.phase:
            case "entry":
                beats.append(Beat(id=beat.id, phase=beat.phase, exhibits=beat.exhibits, prose=framed.entry, event=None, cites=(), decision=None))
            case "explore":
                beats.append(Beat(id=beat.id, phase=beat.phase, exhibits=beat.exhibits, prose={}, event=None, cites=(), decision=None))
            case "decide":
                beats.append(Beat(id=beat.id, phase=beat.phase, exhibits=(), prose={}, event=None, cites=(), decision=skeleton.decision))
            case "reveal" | "after":
                beats.append(Beat(
                    id=beat.id,
                    phase=beat.phase,
                    exhibits=(*beat.exhibits, quote_ids[beat.id]),
                    prose=revealed.prose[beat.id],
                    event=beat.event,
                    cites=revealed.cites[beat.id],
                    decision=None,
                ))
    return tuple(beats)


def assembled(material: Material, skeleton: Skeleton, framed: Framed, revealed: Revealed, central: str, target: str) -> JourneyPlan:
    quote_exhibits = {beat_id: quote_exhibit(material, beat_id, ref) for beat_id, ref in revealed.quotes.items()}
    options = tuple(option.model_copy(update={"response": revealed.responses[option.role]}) for option in framed.options)
    return JourneyPlan(
        id=short_id("plan", material.family.key, material.cut.id),
        family=material.family.key,
        episode=material.episode.id,
        cuts=(material.cut.id,),
        exhibits=(*skeleton.exhibits, *quote_exhibits.values()),
        quotes=(*skeleton.entry_quotes, *revealed.quotes.values()),
        templated=revealed.templated,
        beats=plan_beats(skeleton, framed, revealed, {beat_id: exhibit.id for beat_id, exhibit in quote_exhibits.items()}),
        decisions=(Decision(id=skeleton.decision, cut=material.cut.id, question=None, options=options),),
        central_claim=central,
        payoff=revealed.payoff,
        target=target,
    )
