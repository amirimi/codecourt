"""`plan` with a scripted model: the frame's manifest is the admitted view, code checks every reference, a refusal is
repaired in its slot alone through up to two rounds, a reveal slot still refused takes its template, and a slot with no
template stops the candidate."""

from curator.domain.claims import central_claim
from curator.domain.contracts import Claim, Composition, Evidence
from curator.domain.gates.context import GateContext
from curator.domain.gates.registry import GATES
from curator.domain.drafts import BlindFinding, BlindReview, DraftSentence, FrameDraftOption, FrameReply, LineCite, RevealAnswer, RevealBeat, RevealFinding, RevealResponse, RevealReview, SentenceVerdict, chosen_answer
from curator.domain.outcome import Abstain
from curator.domain.plan import SKELETONS
from curator.services.compose.plan import material_claims, plan
from tests.composing import composer, material, scripted
from tests.reference_episode import CODECOURT_CAPACITY, reference


def first_material():
    return material(reference(), 0)


def claims_of(found) -> tuple[Claim, ...]:
    laid = SKELETONS[found.family.skeleton](found.episode, found.cut, found.family, found.excerpts, found.texts)
    return material_claims(found, laid)


def number(claims: tuple[Claim, ...], kind: str, contains: str) -> int:
    return next(index for index, claim in enumerate(claims, start=1) if claim.kind == kind and contains in claim.text)


def option(role: str, label: str, detail: str, grounding: str, cite: tuple[LineCite, ...]) -> FrameDraftOption:
    return FrameDraftOption.model_validate({"role": role, "labels": (label,), "details": (detail,), "grounding": grounding, "cites": cite})


def frame_answer(cite_line: int, situation: str, label: str = "Carry the proposed rules") -> FrameReply:
    cite = (LineCite(excerpt="sessions", side="after", line=cite_line),)
    return FrameReply(
        topics=("Redirect credentials",),
        areas=("Redirects",),
        situations=(situation,),
        contexts=(CONTEXT,),
        options=(
            option("accept", label, "Strip on any change of scheme, host or port.", "proposed_change", cite),
            option("keep_existing", "Keep the host comparison", "Strip only when the hostname differs.", "existing_code", (LineCite(excerpt="sessions", side="before", line=245),)),
        ),
    )


SITUATION = "Requests stripped Authorization only on a host change. This change compares scheme, host and port."
CONTEXT = "A session follows redirects itself. Before it sends the next request, it decides whether the old credentials still belong."
BLIND_YES = BlindReview(findings=tuple(BlindFinding(rule=rule, verdict="yes", cites=(), note="Holds.") for rule in ("B1", "B2", "B3", "B4", "B5")))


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
    interpretation = number(claims, "interpretation", "lesson")
    return RevealAnswer(
        beats=(
            RevealBeat(beat="R1", tab=sentence("The rules ship", (released,)), title=sentence("{release:v2.20.0} ships the new rules.", (released,)), text=sentence("The release notes describe the change on {date:E3}.", (released, history)), aside=(), quote_first=history, quote_last=history, cites=()),
            RevealBeat(beat="R2", tab=sentence("A redirect breaks", (reported,)), title=sentence(report_template, (reported,)), text=sentence("{issue:4850} says Authorization was stripped and a 401 followed.", (report,)), aside=(), quote_first=report, quote_last=report, cites=(LineCite(excerpt="sessions", side="after", line=132),)),
            RevealBeat(beat="R3", tab=sentence("The follow-up ships", (fixed,)), title=sentence("{release:v2.20.1} ships the follow-up.", (fixed,)), text=sentence("Its notes name default ports.", (later,)), aside=(), quote_first=later, quote_last=later, cites=()),
        ),
        responses=(
            RevealResponse(role="accept", sentences=sentence("You carried what shipped in {release:v2.20.0}, where the explicit port call returned true.", (released, observed))),
            RevealResponse(role="keep_existing", sentences=sentence("At the reviewed revision the explicit port call returned true.", (observed,))),
        ),
        payoff=sentence("Normalise a value that has two spellings before comparing it.", (interpretation,)),
    )


def review_yes(count: int) -> RevealReview:
    return RevealReview(
        sentences=tuple(SentenceVerdict(sentence=f"S{index}", verdict="yes", claims=(), note="") for index in range(1, count + 1)),
        findings=tuple(RevealFinding(rule=rule, verdict="yes", cites=(), note="Holds.") for rule in ("U1", "U2", "U3", "U4", "U5")),
    )


def test_a_scripted_journey_composes_a_plan_whose_frame_manifest_is_the_admitted_view(policy, limits):
    found = first_material()
    claims = claims_of(found)
    model = scripted({
        "frame": [frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "An explicit port counts as a new origin.")],
        "review_reveal": [review_yes(14)],
    })
    composed = plan(found, composer(model, policy, limits))
    assert isinstance(composed, Composition), composed
    frame_manifest = next(manifest for manifest in composed.manifests if manifest.stage == "frame")
    assert set(frame_manifest.versions) == set(found.cut.admitted)
    assert composed.attempts == 2
    plan_record = composed.plan
    assert [beat.phase for beat in plan_record.beats] == ["entry", "explore", "decide", "reveal", "after", "after"]
    assert plan_record.central_claim == central_claim(found.episode, found.cut, claims)
    assert [option.role for option in plan_record.decisions[0].options] == ["accept", "keep_existing"]
    assert plan_record.beats[3].prose["title"][0].rendered == "Released in Requests 2.20.0"
    assert plan_record.beats[3].prose["text"][0].rendered.startswith("Requests 2.20.0 shipped it on ")
    assert plan_record.beats[4].prose["text"][0].rendered == "Issue 4850 says Authorization was stripped and a 401 followed."
    assert "aside" not in plan_record.beats[3].prose and "aside" not in plan_record.beats[5].prose
    report_quote = plan_record.quotes[1]
    version = found.episode.version(report_quote.version_id)
    assert found.texts[version.text_sha256][report_quote.start:report_quote.end] == "The authorization header is stripped and causing eventually 401 error."
    assert all(sentence.claims for beat in plan_record.beats[3:] for slot in beat.prose.values() for sentence in slot)


def test_the_blind_stage_never_reads_the_fix_or_the_report(policy, limits):
    found = first_material()
    claims = claims_of(found)
    model = scripted({
        "frame": [frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "An explicit port counts as a new origin.")],
        "review_reveal": [review_yes(14)],
    })
    plan(found, composer(model, policy, limits))
    for request in model.requests:
        if request.stage in ("frame", "review_blind"):
            assert "4850" not in request.content + request.tail and "4851" not in request.content + request.tail
            assert "default port" not in (request.content + request.tail).lower()


def test_a_cite_of_a_line_that_is_not_shown_sends_the_frame_back_once_with_the_reason(policy, limits):
    found = first_material()
    claims = claims_of(found)
    model = scripted({
        "frame": [frame_answer(400, SITUATION), frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "An explicit port counts as a new origin.")],
        "review_reveal": [review_yes(14)],
    })
    composed = plan(found, composer(model, policy, limits))
    assert isinstance(composed, Composition)
    assert composed.attempts == 3
    retried = [request for request in model.requests if request.stage == "frame"][1]
    assert "sessions after line 400, which is not a shown line" in retried.tail


def test_a_blind_review_no_through_both_repair_rounds_stops_the_candidate_with_review_refused_twice(policy, limits):
    found = first_material()
    refusing = BlindReview(findings=(BlindFinding(rule="B1", verdict="no", cites=("later",), note="It hints at a later failure."),))
    model = scripted({"frame": [frame_answer(132, SITUATION)] * 3, "review_blind": [refusing] * 3})
    stopped = plan(found, composer(model, policy, limits))
    assert isinstance(stopped, Abstain) and stopped.reason == "review_refused_twice"
    assert "It hints at a later failure." in stopped.detail
    assert [request.stage for request in model.requests].count("frame") == 3


def test_a_blind_refusal_of_the_situation_rewrites_the_situation_alone(policy, limits):
    found = first_material()
    claims = claims_of(found)
    refusing = BlindReview(findings=(
        BlindFinding(rule="B1", verdict="yes", cites=(), note="Holds."),
        BlindFinding(rule="B2", verdict="no", cites=("compares scheme, host and port",), note="The shown lines compare more than that."),
        BlindFinding(rule="B3", verdict="yes", cites=(), note="Holds."),
        BlindFinding(rule="B4", verdict="yes", cites=(), note="Holds."),
    ))
    rewritten = "Requests stripped Authorization only on a host change. This change compares every part of the origin."
    model = scripted({
        "frame": [frame_answer(132, SITUATION), frame_answer(132, rewritten, "Ship the new comparison")],
        "review_blind": [refusing, BLIND_YES],
        "reveal": [reveal_answer(claims, "An explicit port counts as a new origin.")],
        "review_reveal": [review_yes(14)],
    })
    composed = plan(found, composer(model, policy, limits))
    assert isinstance(composed, Composition), composed
    repair = [request for request in model.requests if request.stage == "frame"][1]
    assert "Rewrite only these slots: situation." in repair.tail
    entry = composed.plan.beats[0].prose
    accept = composed.plan.decisions[0].options[0]
    assert entry["situation"][0].rendered == rewritten
    assert accept.label == "Carry the proposed rules"


def test_a_placeholder_for_an_issue_outside_the_episode_is_refused_before_the_review(policy, limits):
    found = first_material()
    claims = claims_of(found)
    model = scripted({
        "frame": [frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "{issue:9999} reports a broken redirect."), reveal_answer(claims, "An explicit port counts as a new origin.")],
        "review_reveal": [review_yes(14)],
    })
    composed = plan(found, composer(model, policy, limits))
    assert isinstance(composed, Composition)
    second = [request for request in model.requests if request.stage == "reveal"][1]
    assert "{issue:9999} names nothing in this episode" in second.tail
    assert [request.stage for request in model.requests].count("review_reveal") == 1


def test_a_sentence_refused_through_both_repair_rounds_takes_its_template(policy, limits):
    found = first_material()
    claims = claims_of(found)
    refusing = review_yes(14).model_copy(update={"sentences": (SentenceVerdict(sentence="S1", verdict="no", claims=(), note="Says more than the claim."),)})
    model = scripted({
        "frame": [frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "An explicit port counts as a new origin.")] * 3,
        "review_reveal": [refusing] * 3,
    })
    composed = plan(found, composer(model, policy, limits))
    assert isinstance(composed, Composition), composed
    assert composed.plan.templated == ("R2.tab",)
    assert composed.plan.beats[4].prose["tab"][0].rendered == "Reported"
    assert [finding.rule for finding in composed.findings if finding.verdict == "no"] == []
    assert "sentence:S1" not in {finding.rule for finding in composed.findings if finding.rule.startswith("sentence:") and finding.note == "Says more than the claim."}
    repair = [request for request in model.requests if request.stage == "reveal"][1]
    assert "Rewrite only these slots: R2.tab." in repair.tail


def test_a_payoff_refused_through_both_repair_rounds_stops_the_candidate(policy, limits):
    found = first_material()
    claims = claims_of(found)
    refusing = review_yes(14).model_copy(update={"sentences": (SentenceVerdict(sentence="S6", verdict="no", claims=(), note="The lesson goes past its claim."),)})
    model = scripted({
        "frame": [frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "An explicit port counts as a new origin.")] * 3,
        "review_reveal": [refusing] * 3,
    })
    stopped = plan(found, composer(model, policy, limits))
    assert isinstance(stopped, Abstain) and stopped.reason == "review_refused_twice" and stopped.stage == "reveal"
    assert "The lesson goes past its claim." in stopped.detail


def test_frame_keeps_the_first_candidate_of_each_slot_that_passes_its_checks():
    long = "Requests stripped Authorization only on a host change, before this change. This change compares the scheme, the host and the port."
    reply = frame_answer(132, long).model_copy(update={"situations": (long, SITUATION, "Strips on any origin change."), "topics": ("A topic past its limit for sure", "Redirect credentials")})

    def check(slot: str, text: str) -> list[str]:
        limit = {"situation": 120, "topic": 25}.get(slot, 90)
        if len(text) > limit:
            return [f"{slot} is long"]
        return []

    chosen = chosen_answer(reply, check)
    assert chosen.situation == SITUATION and chosen.topic == "Redirect credentials"


def test_a_frame_span_in_backticks_that_no_shown_code_holds_is_refused_in_its_slot(policy, limits):
    found = first_material()
    claims = claims_of(found)
    model = scripted({
        "frame": [frame_answer(132, SITUATION, "Carry `strip_everything`"), frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "An explicit port counts as a new origin.")],
        "review_reveal": [review_yes(14)],
    })
    composed = plan(found, composer(model, policy, limits))
    assert isinstance(composed, Composition), composed
    repair = [request for request in model.requests if request.stage == "frame"][1]
    assert "Rewrite only these slots: accept.label." in repair.tail
    assert "puts `strip_everything` in backticks" in repair.tail


def test_a_repair_round_sends_the_same_cached_brief_and_the_repair_after_it(policy, limits):
    found = first_material()
    claims = claims_of(found)
    model = scripted({
        "frame": [frame_answer(400, SITUATION), frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "An explicit port counts as a new origin.")],
        "review_reveal": [review_yes(14)],
    })
    plan(found, composer(model, policy, limits))
    first, repair = [request for request in model.requests if request.stage == "frame"]
    assert first.cached and repair.cached and first.content == repair.content
    assert first.tail == "" and repair.tail.startswith("\n\n<previous_draft>")
    assert not any(request.cached for request in model.requests if request.stage.startswith("review"))


def test_a_beat_that_tells_only_a_release_is_written_by_code_whatever_the_model_returns_and_never_reviewed(policy, limits):
    found = first_material()
    claims = claims_of(found)
    model = scripted({
        "frame": [frame_answer(132, SITUATION)],
        "review_blind": [BLIND_YES],
        "reveal": [reveal_answer(claims, "An explicit port counts as a new origin.")],
        "review_reveal": [review_yes(14)],
    })
    composed = plan(found, composer(model, policy, limits))
    assert isinstance(composed, Composition), composed
    reveal_request = next(request for request in model.requests if request.stage == "reveal")
    assert "- R1: phase reveal, tells event E" in reveal_request.content and "Written by code: return no entry for it." in reveal_request.content
    review = next(request for request in model.requests if request.stage == "review_reveal")
    assert "The rules ship" not in review.content and "Released in" not in review.content
    assert "A redirect breaks" in review.content
    assert composed.plan.templated == ()
    evidence = Evidence(episode=found.episode, excerpts=found.excerpts.excerpts, excerpt_observations=(), claims=claims, texts=found.texts)
    context = GateContext(composition=composed, evidence=evidence, family=found.family, policy=policy, capacity=CODECOURT_CAPACITY, limits=limits, catalogue=(), passed_cuts=frozenset())
    assert GATES["T1"](context).passed
