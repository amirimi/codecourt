"""`plan`: the journey for one cut, composed in order (section 9). The family's skeleton lays out the beats, code
decides the options, `frame` and `reveal` write the prose, and the plan is assembled from what they kept. Gates are
decided elsewhere.
"""

from __future__ import annotations

from curator.domain.budget import BudgetExhausted
from curator.domain.claims import build_claims, central_claim
from curator.domain.contracts import Claim, Composition
from curator.domain.offers import offer
from curator.domain.outcome import Abstain
from curator.domain.plan import SKELETONS, Skeleton
from curator.services.briefs import Material
from curator.services.compose.assembly import assembled
from curator.services.compose.frame import frame
from curator.services.compose.options import decide, narrowed
from curator.services.compose.reveal import reveal
from curator.services.compose.session import Composer, Session, Stopped


def material_claims(material: Material, skeleton: Skeleton) -> tuple[Claim, ...]:
    """The claims a plan for this material binds, built the same way every time, so the evidence can be rebuilt. The
    remark a request quotes is a quoted source, so its response can bind the participant's words."""
    sources = skeleton.quote_sources()
    request = offer(material.family, material.episode, material.cut, material.texts, material.anchors).request
    if request is not None:
        sources = (*sources, request.version)
    return build_claims(material.episode, material.cut, sources, material.texts, material.tests)


def plan(material: Material, composer: Composer) -> Composition | Abstain:
    """The journey for one cut, or the reason it stopped. Code decides which options the decision offers, the frame
    words them, and the reveal writes a response for each."""
    rule = SKELETONS.get(material.family.skeleton)
    assert rule is not None, f"no skeleton is named {material.family.skeleton}"
    skeleton = rule(material.episode, material.cut, material.family, material.excerpts, material.texts)
    if isinstance(skeleton, Abstain):
        return skeleton
    claims = material_claims(material, skeleton)
    central = central_claim(material.episode, material.cut, claims)
    if central is None:
        return Abstain(reason="no_discriminating_probe", stage="plan", detail="no observation at the reviewed revision can be the central claim")
    try:
        decided = decide(material, composer, offer(material.family, material.episode, material.cut, material.texts, material.anchors))
        built, observations = narrowed(material, composer, decided.hunks)
    except BudgetExhausted as spent:
        return Abstain(reason="budget_paused", stage="plan", detail=str(spent))
    skeleton = skeleton.model_copy(update={"roles": decided.roles})
    session = Session(composer=composer, material=built, decided=decided)
    try:
        framed = frame(session, skeleton)
        claims = material_claims(built, skeleton)
        number = next(index for index, claim in enumerate(claims, start=1) if claim.id == central)
        revealed = reveal(session, skeleton, claims, number, framed)
    except Stopped as stopped:
        return stopped.abstain
    return Composition(
        plan=assembled(built, skeleton, framed, revealed, central, composer.target),
        findings=(*framed.findings, *revealed.findings),
        manifests=tuple(session.manifests),
        usage=session.usage(),
        attempts=session.attempts,
        narrower=built.episode.narrower,
        narrowed=observations,
    )
