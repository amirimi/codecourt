"""`plan` with a scripted model: the frame's manifest is the admitted view, code checks every reference, one retry
follows a refusal, and a second refusal stops the candidate."""

from curator.domain.claims import central_claim
from curator.domain.contracts import Claim, Composition
from curator.domain.prose import PlaceholderContext
from curator.domain.drafts import BlindFinding, BlindReview, DraftSentence, FrameOption, FrameReply, chosen_answer, LineCite, RevealAnswer, RevealBeat, RevealFinding, RevealResponse, RevealReview, SentenceVerdict
from curator.domain.outcome import Abstain
from curator.domain.plan import SKELETONS
from curator.services.compose import material_claims, plan
from tests.composing import LIMITS, composer, material, scripted
from tests.reference_episode import reference


def first_material():
    return material(reference(), 0)


def claims_of(found) -> tuple[Claim, ...]:
    laid = SKELETONS[found.family.skeleton](found.episode, found.cut, found.family, found.excerpts, found.texts)
    return material_claims(found, laid)


def number(claims: tuple[Claim, ...], kind: str, contains: str) -> int:
    return next(index for index, claim in enumerate(claims, start=1) if claim.kind == kind and contains in claim.text)


def frame_answer(cite_line: int, situation: str) -> FrameReply:
    cite = (LineCite(excerpt="sessions", side="after", line=cite_line),)
    return FrameReply(
        topic="Redirect credentials",
        area="Redirects",
        situations=(situation,),
        options=(
            FrameOption(role="accept", label="Carry the proposed rules", detail="Strip on any change of scheme, host or port.", grounding="proposed_change", cites=cite),
            FrameOption(role="accept_narrower", label="Strip only on a scheme change", detail="Strip only when https becomes plain http.", grounding="counterfactual", cites=cite),
            FrameOption(role="keep_existing", label="Keep the host comparison", detail="Strip only when the hostname differs.", grounding="existing_code", cites=(LineCite(excerpt="sessions", side="before", line=245),)),
            FrameOption(role="defer", label="Hold for more redirect tests", detail="Ask for tests across ports first.", grounding="counterfactual", cites=(LineCite(excerpt="tests", side="after", line=1612),)),
        ),
    )


SITUATION = "Requests stripped Authorization only on a host change. This change compares scheme, host and port."
BLIND_YES = BlindReview(findings=tuple(BlindFinding(rule=rule, verdict="yes", cites=(), note="Holds.") for rule in ("B1", "B2", "B3", "B4")))


def sentence(template: str, claims: tuple[int, ...]) -> tuple[DraftSentence, ...]:
    return (DraftSentence(template=template, claims=claims),)


def reveal_answer(claims: tuple[Claim, ...], report_template: str) -> RevealAnswer:
    released = number(claims, "recorded_fact", "release v2.20.0")
    reported = number(claims, "recorded_fact", "reported: issue 4850")
    fixed = number(claims, "recorded_fact", "release v2.20.1")
    observed = number(claims, "observation", 'At the head of pull request 4718 as merged, should_strip_auth("https://example.com:443/foo"')
    history = number(claims, "attributed_position", "Requests removes Authorization header")
    report = number(claims, "attributed_position", "The authorization header is stripped")
    later = number(claims, "attributed_position", "Fixed bug with unintended")
    absence = number(claims, "absence", "No test")
    interpretation = number(claims, "interpretation", "lesson")
    return RevealAnswer(
        beats=(
            RevealBeat(beat="R1", tab=sentence("The rules ship", (released,)), title=sentence("{release:v2.20.0} ships the new rules.", (released,)), text=sentence("The release notes describe the change on {date:E3}.", (released, history)), aside=(), quote_first=history, quote_last=history, cites=()),
            RevealBeat(beat="R2", tab=sentence("A redirect breaks", (reported,)), title=sentence(report_template, (reported,)), text=sentence("{issue:4850} says Authorization was stripped and a 401 followed.", (report,)), aside=(), quote_first=report, quote_last=report, cites=(LineCite(excerpt="sessions", side="after", line=132),)),
            RevealBeat(beat="R3", tab=sentence("The follow-up ships", (fixed,)), title=sentence("{release:v2.20.1} ships the follow-up.", (fixed,)), text=sentence("Its notes name default ports.", (later,)), aside=(), quote_first=later, quote_last=later, cites=()),
        ),
        responses=(
            RevealResponse(role="accept", sentences=sentence("You carried what shipped in {release:v2.20.0}.", (released,))),
            RevealResponse(role="accept_narrower", sentences=sentence("The project shipped the full comparison in {release:v2.20.0}.", (released,))),
            RevealResponse(role="keep_existing", sentences=sentence("At the reviewed revision the explicit port call returned true.", (observed,))),
            RevealResponse(role="defer", sentences=sentence("No test passed an explicit default port against none.", (absence,))),
        ),
        payoff=sentence("Normalise a value that has two spellings before comparing it.", (interpretation,)),
    )


def review_yes(count: int) -> RevealReview:
    return RevealReview(
        sentences=tuple(SentenceVerdict(sentence=f"S{index}", verdict="yes", claims=(), note="") for index in range(1, count + 1)),
        findings=tuple(RevealFinding(rule=rule, verdict="yes", cites=(), note="Holds.") for rule in ("U1", "U2", "U3", "U4")),
    )


def test_a_scripted_journey_composes_a_plan_whose_frame_manifest_is_the_admitted_view(policy):
    found = first_material()
    claims = claims_of(found)
    model = scripted({
        "frame": [frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "An explicit port counts as a new origin.")],
        "review_reveal": [review_yes(14)],
    })
    composed = plan(found, composer(model, policy))
    assert isinstance(composed, Composition), composed
    frame_manifest = next(manifest for manifest in composed.manifests if manifest.stage == "frame")
    assert set(frame_manifest.versions) == set(found.cut.admitted)
    assert composed.attempts == 2
    plan_record = composed.plan
    assert [beat.phase for beat in plan_record.beats] == ["entry", "explore", "decide", "reveal", "after", "after"]
    assert plan_record.central_claim == central_claim(found.episode, found.cut, claims)
    assert [option.role for option in plan_record.decisions[0].options] == ["accept", "accept_narrower", "keep_existing", "defer"]
    assert plan_record.beats[3].prose["title"][0].rendered == "Requests 2.20.0 ships the new rules."
    report_quote = plan_record.quotes[1]
    version = found.episode.version(report_quote.version_id)
    assert found.texts[version.text_sha256][report_quote.start:report_quote.end] == "The authorization header is stripped and causing eventually 401 error."
    assert all(sentence.claims for beat in plan_record.beats[3:] for slot in beat.prose.values() for sentence in slot)


def test_the_blind_stage_never_reads_the_fix_or_the_report(policy):
    found = first_material()
    claims = claims_of(found)
    model = scripted({
        "frame": [frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "An explicit port counts as a new origin.")],
        "review_reveal": [review_yes(14)],
    })
    plan(found, composer(model, policy))
    for request in model.requests:
        if request.stage in ("frame", "review_blind"):
            assert "4850" not in request.content and "4851" not in request.content
            assert "default port" not in request.content.lower()


def test_a_cite_of_a_line_that_is_not_shown_sends_the_frame_back_once_with_the_reason(policy):
    found = first_material()
    claims = claims_of(found)
    model = scripted({
        "frame": [frame_answer(400, SITUATION), frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "An explicit port counts as a new origin.")],
        "review_reveal": [review_yes(14)],
    })
    composed = plan(found, composer(model, policy))
    assert isinstance(composed, Composition)
    assert composed.attempts == 3
    retried = [request for request in model.requests if request.stage == "frame"][1]
    assert "sessions after line 400, which is not a shown line" in retried.content


def test_a_blind_review_no_twice_stops_the_candidate_with_review_refused_twice(policy):
    found = first_material()
    refusing = BlindReview(findings=(BlindFinding(rule="B1", verdict="no", cites=("later",), note="It hints at a later failure."),))
    model = scripted({"frame": [frame_answer(132, SITUATION)] * 2, "review_blind": [refusing, refusing]})
    stopped = plan(found, composer(model, policy))
    assert isinstance(stopped, Abstain) and stopped.reason == "review_refused_twice"
    assert "It hints at a later failure." in stopped.detail


def test_a_placeholder_for_an_issue_outside_the_episode_is_refused_before_the_review(policy):
    found = first_material()
    claims = claims_of(found)
    model = scripted({
        "frame": [frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "{issue:9999} reports a broken redirect."), reveal_answer(claims, "An explicit port counts as a new origin.")],
        "review_reveal": [review_yes(14)],
    })
    composed = plan(found, composer(model, policy))
    assert isinstance(composed, Composition)
    second = [request for request in model.requests if request.stage == "reveal"][1]
    assert "{issue:9999} names nothing in this episode" in second.content
    assert [request.stage for request in model.requests].count("review_reveal") == 1


def test_a_second_review_no_on_a_sentence_sends_the_reveal_back_and_a_second_no_stops(policy):
    found = first_material()
    claims = claims_of(found)
    refusing = review_yes(14).model_copy(update={"sentences": (SentenceVerdict(sentence="S1", verdict="no", claims=(), note="Says more than the claim."),)})
    model = scripted({
        "frame": [frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "An explicit port counts as a new origin.")] * 2,
        "review_reveal": [refusing, refusing],
    })
    stopped = plan(found, composer(model, policy))
    assert isinstance(stopped, Abstain) and stopped.reason == "review_refused_twice" and stopped.stage == "reveal"


def test_frame_keeps_the_longest_situation_that_fits_its_slot():
    long = "Requests stripped Authorization only on a host change, before this change. This change compares the scheme, the host and the port."
    reply = frame_answer(132, long).model_copy(update={"situations": (long, SITUATION, "Strips on any origin change.")})
    chosen = chosen_answer(reply, PlaceholderContext(project="Requests", pulls=frozenset(), issues=frozenset(), releases=frozenset(), events={}, advisories={}), LIMITS)
    assert chosen.situation == SITUATION
