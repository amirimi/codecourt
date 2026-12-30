"""Validate: every gate holds for the hand-built pair, and each edit below breaks one gate, whose id becomes the
abstention reason."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

import pytest

from curator.domain.code_shape import changed_lines
from curator.domain.contracts import (
    CatalogueEntry,
    Claim,
    EvidenceRef,
    ExcerptSide,
    Exhibit,
    Finding,
    Sentence,
    Verdict,
)
from curator.domain.evidence_text import excerpt_text, kept_text, sha256_of
from curator.domain.families import LINEAGE
from curator.domain.gates.registry import GATES
from curator.domain.outcome import UNIVERSAL_GATES
from curator.domain.python_reader import PythonReader
from curator.domain.source_shape import Ranges
from curator.services.validate import first_failure
from tests.acceptance import edits
from tests.acceptance.edits import Run
from tests.acceptance.pair import (
    REPORT_QUOTE,
    Journey,
    blob_id,
    pair,
    reviewed,
    sources,
    text_ref,
)
from tests.golden.blobs import BASE_4851, HEAD_4718, SESSIONS

PAIR = pair()
REVIEWED = reviewed(PAIR.first)
REVIEW_GATES = LINEAGE.model_copy(update={"gates": (*LINEAGE.gates, "V1", "V2")})


def first(journey: Journey) -> Run:
    return Run(journey=journey, family=LINEAGE, catalogue=(), passed=frozenset())


def under_review(journey: Journey) -> Run:
    return Run(journey=journey, family=REVIEW_GATES, catalogue=(), passed=frozenset())


def edit_objection(update: dict) -> Run:
    episode = REVIEWED.evidence.episode
    assert episode.objection is not None
    return under_review(edits.with_episode(REVIEWED, episode.model_copy(update={"objection": episode.objection.model_copy(update=update)})))


def comment_by_the_author() -> Run:
    author = edits.version(REVIEWED, "av_pull_4718").author
    return under_review(edits.edit_version(REVIEWED, "av_remark", {"author": author}))


def comment_on_another_commit() -> Run:
    return edit_objection({"commit": BASE_4851})


def comment_on_a_line_left_out() -> Run:
    return edit_objection({"line": 1})


def comment_admitted_before_the_decision() -> Run:
    first_cut, second_cut = REVIEWED.evidence.episode.cuts
    admitted = first_cut.model_copy(update={"admitted": (*first_cut.admitted, "av_remark")})
    return under_review(edits.with_episode(REVIEWED, REVIEWED.evidence.episode.model_copy(update={"cuts": (admitted, second_cut)})))


def comment_on_a_function_the_revision_leaves_alone() -> Run:
    return edit_objection({"line": 250})


def said(text: str, claims: tuple[str, ...]) -> Sentence:
    return Sentence(template=text, rendered=text, claims=claims)


def central_claim_of_wrong_kind() -> Run:
    return first(edits.edit_plan(PAIR.first, {"central_claim": "cl_report"}))


def central_claim_without_observation() -> Run:
    return first(edits.edit_claim(PAIR.first, "cl_strip", {"observations": ("obs_missing",)}))


def changed_byte_in_stored_object() -> Run:
    evidence = PAIR.first.evidence
    key = edits.version(PAIR.first, "av_issue_4850").text_sha256
    assert key is not None
    texts = {**evidence.texts, key: evidence.texts[key].replace("authorization", "authorizatioN", 1)}
    return first(edits.with_evidence(PAIR.first, evidence.model_copy(update={"texts": texts})))


def collection_not_read_to_its_end() -> Run:
    return first(edits.edit_version(PAIR.first, "av_issue_4850", {"complete": False}))


def code_under_no_osi_licence() -> Run:
    return first(edits.edit_version(PAIR.first, blob_id(SESSIONS, HEAD_4718), {"license": "LicenseRef-proprietary"}))


def excerpt_text_swapped(journey: Journey, excerpt_id: str, text: str) -> Journey:
    found = edits.excerpt(journey, excerpt_id)
    side = found.after.model_copy(update={"sha256": sha256_of(text)})
    return edits.edit_excerpt(journey, found.model_copy(update={"after": side}), {side.sha256: text})


def one_excerpt_line_altered() -> Run:
    found = edits.excerpt(PAIR.first, "ex_4718_sessions")
    text = PAIR.first.evidence.texts[found.after.sha256].replace("return True", "return  True", 1)
    return first(excerpt_text_swapped(PAIR.first, "ex_4718_sessions", text))


def members_reordered() -> Run:
    found = edits.excerpt(PAIR.first, "ex_4718_sessions")
    blob = PAIR.first.evidence.texts[edits.version(PAIR.first, found.after.blob_version).object_sha256]
    text = kept_text(PythonReader(), blob, ((16, 16), (93, 96), (247, 265), (133, 133), (118, 132)), ())
    return first(excerpt_text_swapped(PAIR.first, "ex_4718_sessions", text))


def statement_inside_function_removed() -> Run:
    found = edits.excerpt(PAIR.first, "ex_4718_sessions")
    blob = PAIR.first.evidence.texts[edits.version(PAIR.first, found.after.blob_version).object_sha256]
    kept = ((16, 16), (93, 96), (118, 133), (247, 259), (262, 265))
    text = kept_text(PythonReader(), blob, kept, ())
    side = found.after.model_copy(update={"kept": kept, "sha256": sha256_of(text)})
    return first(edits.edit_excerpt(PAIR.first, found.model_copy(update={"after": side}), {side.sha256: text}))


def as_tests(journey: Journey) -> Journey:
    episode = journey.evidence.episode
    return edits.with_episode(journey, episode.model_copy(update={"probes": tuple(probe.model_copy(update={"tier": "tests"}) for probe in episode.probes)}))


def side_marked(journey: Journey, side: ExcerptSide, kept: Ranges, markers: Ranges) -> tuple[ExcerptSide, str]:
    blob = journey.evidence.texts[edits.version(journey, side.blob_version).object_sha256]
    text = kept_text(PythonReader(), blob, kept, markers)
    return side.model_copy(update={"kept": kept, "markers": markers, "sha256": sha256_of(text)}), text


def rebuild_auth_marked(journey: Journey, marked: tuple[str, ...]) -> Journey:
    """rebuild_auth shown down to its `if` block's comment, its last eight lines marked on both sides."""
    found = edits.excerpt(journey, "ex_4718_sessions")
    assert found.before is not None
    before, before_text = side_marked(journey, found.before, ((16, 16), (93, 96), (231, 245)), ((246, 253),))
    after, after_text = side_marked(journey, found.after, ((16, 16), (93, 96), (118, 133), (247, 257)), ((258, 265),))
    edited = found.model_copy(update={"before": before, "after": after, "marked": marked})
    return edits.edit_excerpt(journey, edited, {before.sha256: before_text, after.sha256: after_text})


def marked_member_unnamed() -> Run:
    return first(rebuild_auth_marked(as_tests(PAIR.first), ()))


def exhibit_version_dated_after_boundary() -> Run:
    return first(edits.edit_version(PAIR.first, blob_id(SESSIONS, HEAD_4718), {"available_by": datetime(2018, 10, 1, tzinfo=UTC)}))


def frame_read_a_later_version() -> Run:
    composition = PAIR.first.composition
    manifests = tuple(manifest.model_copy(update={"versions": (*manifest.versions, "av_issue_4850")}) for manifest in composition.manifests)
    return first(edits.with_composition(PAIR.first, composition.model_copy(update={"manifests": manifests})))


def option_states_the_later_fix() -> Run:
    return first(edits.edit_option(PAIR.first, "accept_narrower", {"detail": "Treat default ports as equal first"}))


def situation_says_leak() -> Run:
    situation = (said("`rebuild_auth` can leak `Authorization` to another host.", ()),)
    prose = {**edits.beat(PAIR.first, "b_entry").prose, "situation": situation}
    return first(edits.edit_beat(PAIR.first, "b_entry", {"prose": prose}))


def blind_review_says_no() -> Run:
    composition = PAIR.first.composition
    replaced = [finding for finding in composition.findings if finding.rule != "B1"]
    replaced.append(Finding(rule="B1", verdict="no", cites=(), note="names the outcome"))
    return first(edits.with_composition(PAIR.first, composition.model_copy(update={"findings": tuple(replaced)})))


def label_over_its_limit() -> Run:
    return first(edits.edit_option(PAIR.first, "request", {"label": "Hold until every redirect rule has a test of its own"}))


def placeholder_outside_the_episode() -> Run:
    response = (Sentence(template="{issue:9999} asked for this.", rendered="Issue 9999 asked for this.", claims=("cl_merge_4718",)),)
    return first(edits.edit_option(PAIR.first, "request", {"response": response}))


def typed_number() -> Run:
    return first(edits.edit_option(PAIR.first, "request", {"response": (said("The project merged it 11 days after review.", ("cl_merge_4718",)),)}))


def backticks_nothing_holds() -> Run:
    return first(edits.edit_option(PAIR.first, "request", {"response": (said("The project kept `strip_everything` out.", ("cl_merge_4718",)),)}))


def login_in_a_response() -> Run:
    return first(edits.edit_option(PAIR.first, "request", {"response": (said("bmerry merged it.", ("cl_merge_4718",)),)}))


def unbound_after_sentence() -> Run:
    prose = {**edits.beat(PAIR.first, "b_release").prose, "title": (said("The new rule reaches a release.", ()),)}
    return first(edits.edit_beat(PAIR.first, "b_release", {"prose": prose}))


def long_quote() -> Run:
    evidence = PAIR.first.evidence
    text = evidence.texts[edits.version(PAIR.first, "av_issue_4850").text_sha256 or ""]
    end = text.index(REPORT_QUOTE) + len(REPORT_QUOTE)
    start = end - 400
    quote = EvidenceRef(version_id="av_issue_4850", start=start, end=end, sha256=sha256_of(text[start:end]))
    plan = edits.plan_of(PAIR.first)
    old = text_ref_of_report()
    quotes = tuple(swap_quote(each, old, quote) for each in plan.quotes)
    exhibits = tuple(swap_exhibit(exhibit, old.sha256, quote.sha256) for exhibit in plan.exhibits)
    journey = edits.edit_plan(PAIR.first, {"quotes": quotes, "exhibits": exhibits})
    return first(edits.edit_claim(journey, "cl_report", {"refs": (quote,)}))


def text_ref_of_report() -> EvidenceRef:
    return next(quote for quote in edits.plan_of(PAIR.first).quotes if quote.version_id == "av_issue_4850")


def swap_quote(each: EvidenceRef, old: EvidenceRef, new: EvidenceRef) -> EvidenceRef:
    if each.sha256 == old.sha256:
        return new
    return each


def swap_exhibit(exhibit: Exhibit, old: str, new: str) -> Exhibit:
    if exhibit.ref == old:
        return exhibit.model_copy(update={"ref": new})
    return exhibit


def journey_review_answers(verdict: Verdict) -> Run:
    composition = PAIR.first.composition
    replaced = [finding for finding in composition.findings if finding.rule != "U3"]
    replaced.append(Finding(rule="U3", verdict=verdict, cites=(), note=""))
    return first(edits.with_composition(PAIR.first, composition.model_copy(update={"findings": tuple(replaced)})))


def journey_review_no() -> Run:
    return journey_review_answers("no")


def payoff_names_shown_code() -> Run:
    return first(edits.edit_plan(PAIR.first, {"payoff": (said("Read should_strip_auth before trusting a redirect.", ("cl_lesson",)),)}))


def response_binds_a_kind_its_role_refuses() -> Run:
    query = {"pattern": "example\\.com:443", "paths": (SESSIONS,), "revision": HEAD_4718, "found": False}
    claim = Claim.model_validate({"id": "cl_absent", "kind": "absence", "text": "", "refs": (), "observations": (), "event": None, "query": query, "available_by": None})
    journey = edits.add_claim(PAIR.first, claim)
    return first(edits.edit_option(journey, "accept", {"response": (said("No test tried this input before the merge.", ("cl_absent",)),)}))


def absence_without_absence_claim() -> Run:
    return first(edits.edit_option(PAIR.first, "request", {"response": (said("No test tried this input before the merge.", ("cl_merge_4718",)),)}))


def published_case_at_the_same_cut() -> Run:
    entry = CatalogueEntry(case="redirect-auth-root-uri", repository="psf/requests", subject_url="https://github.com/psf/requests/pull/4718", reviewed=HEAD_4718, changed_lines=frozenset())
    return Run(journey=PAIR.first, family=LINEAGE, catalogue=(entry,), passed=frozenset())


def published_case_sharing_half_its_lines() -> Run:
    found = edits.excerpt(PAIR.first, "ex_4718_sessions")
    assert found.before is not None
    texts = PAIR.first.evidence.texts
    lines = changed_lines(texts[found.before.sha256], texts[found.after.sha256])
    entry = CatalogueEntry(case="elsewhere", repository="psf/requests", subject_url="https://github.com/psf/requests/pull/1", reviewed="0" * 40, changed_lines=lines)
    return Run(journey=PAIR.first, family=LINEAGE, catalogue=(entry,), passed=frozenset())


def no_probe_differs() -> Run:
    journey = PAIR.first
    for probe in ("d1", "d2", "d3", "d4"):
        journey = edits.edit_observation(journey, f"obs_{probe}_ea9436a5", {"value": True})
    return first(journey)


def observation_ran_once() -> Run:
    return first(edits.edit_observation(PAIR.first, f"obs_d2_{BASE_4851[:8]}", {"repeats": 1}))


def attribution_to_another_pull() -> Run:
    episode = PAIR.first.evidence.episode
    assert episode.attribution is not None
    return first(edits.with_episode(PAIR.first, episode.model_copy(update={"attribution": episode.attribution.model_copy(update={"pull": 4851})})))


def report_cites_an_unexecuted_line() -> Run:
    cite = edits.beat(PAIR.first, "b_report").cites[0]
    blob = PAIR.first.evidence.texts[edits.version(PAIR.first, cite.version_id).object_sha256]
    line = blob.splitlines(keepends=True)[129]
    moved = cite.model_copy(update={"start": 130, "end": 130, "sha256": sha256_of(line)})
    return first(edits.edit_beat(PAIR.first, "b_report", {"cites": (moved,)}))


def excerpt_never_run_alone() -> Run:
    evidence = PAIR.first.evidence
    kept = tuple(found for found in evidence.excerpt_observations if not found.id.startswith("xobs_d1_857e9b7a"))
    return first(edits.with_evidence(PAIR.first, evidence.model_copy(update={"excerpt_observations": kept})))


def report_joined_to_code_without_closes() -> Run:
    journey = PAIR.first
    episode = journey.evidence.episode
    journey = edits.with_episode(journey, episode.model_copy(update={"relationships": ()}))
    prose = {**edits.beat(journey, "b_report").prose}
    prose["text"] = (Sentence(template="{issue:4850} reports a 401, and `should_strip_auth` returns `True` for that input.", rendered="Issue 4850 reports a 401, and `should_strip_auth` returns `True` for that input.", claims=("cl_report", "cl_strip")),)
    return first(edits.edit_beat(journey, "b_report", {"prose": prose}))


def executed_line_left_unshown() -> Run:
    found = edits.observation(PAIR.first, "obs_d1_857e9b7a")
    return first(edits.edit_observation(PAIR.first, "obs_d1_857e9b7a", {"lines": (*found.lines, 140)}))


def response_binding_only_a_merge() -> Run:
    sentence = Sentence(template="{pr:4718} merged on {date:E1}.", rendered="Pull request 4718 merged on 14 September 2018.", claims=("cl_merge_4718",))
    return first(edits.edit_option(PAIR.first, "keep_existing", {"response": (sentence,)}))


def kept_sides(kept_before: tuple[tuple[int, int], ...], kept_after: tuple[tuple[int, int], ...]) -> Run:
    journey = PAIR.first
    found = edits.excerpt(journey, "ex_4718_sessions")
    texts = {}
    sides = {}
    for name, made, kept in (("before", found.before, kept_before), ("after", found.after, kept_after)):
        assert made is not None
        blob = journey.evidence.texts[edits.version(journey, made.blob_version).object_sha256]
        text = kept_text(PythonReader(), blob, kept, ())
        sides[name] = made.model_copy(update={"kept": kept, "sha256": sha256_of(text)})
        texts[sides[name].sha256] = text
    return first(edits.edit_excerpt(journey, found.model_copy(update=sides), texts))


def excerpt_that_does_not_parse() -> Run:
    return kept_sides(((16, 16), (93, 96)), ((16, 16), (93, 96), (118, 133)))


def changed_member_left_out_unnamed() -> Run:
    return kept_sides(((16, 16), (93, 116)), ((16, 16), (93, 133)))


def report_that_nothing_closes() -> Run:
    journey = PAIR.first
    return first(edits.with_episode(journey, journey.evidence.episode.model_copy(update={"relationships": ()})))


FAILURES: tuple[tuple[str, Callable[[], Run]], ...] = (
    ("W1", central_claim_of_wrong_kind),
    ("W2", central_claim_without_observation),
    ("S1", changed_byte_in_stored_object),
    ("S2", collection_not_read_to_its_end),
    ("S3", code_under_no_osi_licence),
    ("C1", one_excerpt_line_altered),
    ("C1", members_reordered),
    ("C2", statement_inside_function_removed),
    ("C5", excerpt_that_does_not_parse),
    ("C6", changed_member_left_out_unnamed),
    ("C7", marked_member_unnamed),
    ("T1", exhibit_version_dated_after_boundary),
    ("T2", frame_read_a_later_version),
    ("T3", option_states_the_later_fix),
    ("T4", situation_says_leak),
    ("T5", blind_review_says_no),
    ("P1", label_over_its_limit),
    ("P2", placeholder_outside_the_episode),
    ("P3", typed_number),
    ("P4", backticks_nothing_holds),
    ("P5", login_in_a_response),
    ("P6", unbound_after_sentence),
    ("P7", long_quote),
    ("P8", journey_review_no),
    ("P9", payoff_names_shown_code),
    ("P10", response_binds_a_kind_its_role_refuses),
    ("P11", absence_without_absence_claim),
    ("K1", published_case_at_the_same_cut),
    ("K1", published_case_sharing_half_its_lines),
    ("E1", no_probe_differs),
    ("E2", observation_ran_once),
    ("E3", attribution_to_another_pull),
    ("E4", report_cites_an_unexecuted_line),
    ("E5", excerpt_never_run_alone),
    ("E6", report_joined_to_code_without_closes),
    ("E7", executed_line_left_unshown),
    ("E8", report_that_nothing_closes),
    ("R1", response_binding_only_a_merge),
    ("V1", comment_by_the_author),
    ("V1", comment_on_another_commit),
    ("V1", comment_on_a_line_left_out),
    ("V1", comment_admitted_before_the_decision),
    ("V2", comment_on_a_function_the_revision_leaves_alone),
)


@pytest.mark.parametrize("run", [first(PAIR.first), under_review(REVIEWED)], ids=["merged", "under review"])
def test_every_gate_holds_for_the_hand_built_pair(run, policy, limits):
    found = edits.results(run, policy, limits)
    assert [result.id for result in found] == [*UNIVERSAL_GATES, *run.family.gates]
    assert [result for result in found if not result.passed] == []
    assert first_failure(found) is None


@pytest.mark.parametrize(("gate_id", "broken"), FAILURES, ids=[f"{gate_id}-{broken.__name__}" for gate_id, broken in FAILURES])
def test_each_broken_rule_fails_its_gate_and_becomes_the_abstention_reason(gate_id, broken, policy, limits):
    found = edits.results(broken(), policy, limits)
    assert not edits.gate(found, gate_id).passed
    stopped = first_failure(found)
    assert stopped is not None
    assert (stopped.reason, stopped.stage) == (gate_id, "validate")


def test_every_gate_this_build_decides_has_a_failing_case():
    decided = set(GATES) - {"L0"}
    assert decided == {gate_id for gate_id, _ in FAILURES}


def test_a_reordered_member_and_a_removed_statement_also_fail_c2(policy, limits):
    for broken in (members_reordered, statement_inside_function_removed, one_excerpt_line_altered):
        assert not edits.gate(edits.results(broken(), policy, limits), "C2").passed


def test_a_marker_in_a_harness_journey_fails_c2(policy, limits):
    found = edits.results(first(rebuild_auth_marked(PAIR.first, ("SessionRedirectMixin.rebuild_auth",))), policy, limits)
    assert not edits.gate(found, "C2").passed
    assert edits.gate(found, "C7").passed


def test_naming_the_marked_member_lets_c1_c2_c5_and_c7_hold_in_a_tests_journey(policy, limits):
    found = edits.results(first(rebuild_auth_marked(as_tests(PAIR.first), ("SessionRedirectMixin.rebuild_auth",))), policy, limits)
    assert [gate_id for gate_id in ("C1", "C2", "C5", "C6", "C7") if not edits.gate(found, gate_id).passed] == []


def test_an_absence_claim_lets_the_sentence_stand(policy, limits):
    run = absence_without_absence_claim()
    query = {"pattern": "example\\.com:443", "paths": (SESSIONS,), "revision": HEAD_4718, "found": False}
    claim = Claim.model_validate({"id": "cl_absent", "kind": "absence", "text": "", "refs": (), "observations": (), "event": None, "query": query, "available_by": None})
    journey = edits.add_claim(run.journey, claim)
    journey = edits.edit_option(journey, "request", {"response": (said("No test tried this input before the merge.", ("cl_merge_4718", "cl_absent")),)})
    assert edits.gate(edits.results(first(journey), policy, limits), "P11").passed


def test_a_quote_with_one_word_changed_does_not_resolve(policy, limits):
    plan = edits.plan_of(PAIR.first)
    report = text_ref_of_report()
    altered = report.model_copy(update={"sha256": sha256_of("The authorization header is kept and causing eventually 401 error.")})
    journey = edits.edit_plan(PAIR.first, {"quotes": tuple(swap_quote(each, report, altered) for each in plan.quotes)})
    found = edits.results(first(journey), policy, limits)
    assert not edits.gate(found, "P7").passed
    assert text_ref(sources(), "av_issue_4850", REPORT_QUOTE) == report


def test_an_unsure_journey_answer_passes_p8_and_a_no_fails_it(policy, limits):
    assert edits.gate(edits.results(journey_review_answers("unsure"), policy, limits), "P8").passed
    assert not edits.gate(edits.results(journey_review_answers("no"), policy, limits), "P8").passed


def test_a_report_beat_with_no_claim_into_the_report_is_refused_in_its_text_slot(policy, limits):
    unattributed = (Sentence(template="`should_strip_auth` returns `True` for that input.", rendered="`should_strip_auth` returns `True` for that input.", claims=("cl_strip",)),)
    prose = dict.fromkeys(edits.beat(PAIR.first, "b_report").prose, unattributed)
    found = edits.gate(edits.results(first(edits.edit_beat(PAIR.first, "b_report", {"prose": prose})), policy, limits), "E6")
    assert not found.passed
    assert "b_report.text says what the report describes" in found.detail


def test_an_excerpt_without_stored_text_is_cut_from_its_blob_again():
    found = edits.excerpt(PAIR.first, "ex_4718_sessions")
    evidence = PAIR.first.evidence
    texts = {key: text for key, text in evidence.texts.items() if key != found.after.sha256}
    assert excerpt_text(evidence.model_copy(update={"texts": texts}), found.after) == evidence.texts[found.after.sha256]
