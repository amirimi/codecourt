"""The skeletons give section 15's beats for the reference episode, and the claims are those section 9 tabulates."""

from datetime import UTC, date, datetime

from curator.domain.claims import build_claims, central_claim, release_section, segments, told_kind
from curator.domain.contracts import ChainLink, HistoryEvent, sha256_text
from curator.domain.families import HELD, LINEAGE, REGISTRY
from curator.domain.outcome import Abstain
from curator.domain.plan import SKELETONS, Skeleton
from tests.reference_episode import Reference, reference


def skeleton(built: Reference) -> Skeleton:
    """The journey's skeleton on the change that began the behaviour. The consequence's cut is never composed."""
    record = built.first()
    laid = SKELETONS[LINEAGE.skeleton](built.episode, record, LINEAGE, built.excerpts[record.id], built.texts)
    assert not isinstance(laid, Abstain), laid
    return laid


def told(built: Reference, laid: Skeleton) -> list[tuple[str, str, date]]:
    beats = []
    for beat in laid.told():
        event = built.episode.event(beat.event or "")
        assert event is not None
        beats.append((beat.phase, event.kind, event.at.astimezone(UTC).date()))
    return beats


def test_the_introducing_change_reveals_its_release_then_tells_the_report_and_the_fix_release():
    built = reference()
    first = skeleton(built)
    assert [beat.phase for beat in first.beats] == ["entry", "explore", "decide", "reveal", "after", "after"]
    assert told(built, first) == [
        ("reveal", "released", date(2018, 10, 18)),
        ("after", "reported", date(2018, 10, 29)),
        ("after", "released", date(2018, 11, 8)),
    ]
    assert [beat.cites_executed for beat in first.told()] == [False, True, False]


def test_code_is_disclosed_at_entry_views_on_request_and_events_after_the_decision():
    built = reference()
    first = skeleton(built)
    disclosed = {exhibit.kind: exhibit.disclose for exhibit in first.exhibits}
    assert disclosed == {"code": "entry", "view": "on_request", "event": "after_decision"}
    for exhibit in first.exhibits:
        if exhibit.disclose != "after_decision":
            assert exhibit.available_by is not None and exhibit.available_by <= built.first().boundary
    assert all(beat.quote_source is not None for beat in first.told())


def test_a_correction_without_a_report_abstains_with_no_report():
    built = reference()
    without = built.episode.model_copy(update={"events": tuple(event for event in built.episode.events if event.kind != "reported")})
    family = next(iter(REGISTRY.families.values()))
    stopped = SKELETONS[family.skeleton](without, built.first(), family, built.excerpts[built.first().id], built.texts)
    assert isinstance(stopped, Abstain) and stopped.reason == "no_report"


def test_a_report_from_the_fix_description_is_the_report_when_no_issue_is_closed():
    built = reference()
    without = built.episode.model_copy(update={"relationships": tuple(entry for entry in built.episode.relationships if entry.kind != "closes")})
    family = next(iter(REGISTRY.families.values()))
    laid = SKELETONS[family.skeleton](without, built.first(), family, built.excerpts[built.first().id], built.texts)
    assert not isinstance(laid, Abstain), laid
    assert ("after", "reported", date(2018, 10, 29)) in told(built, laid)


def test_claims_cover_every_kind_but_structural_and_the_central_claim_is_an_observation_at_reviewed():
    built = reference()
    first = skeleton(built)
    record = built.first()
    tests = {path: built.code[record.id].blob(path, record.code.reviewed) or "" for path in built.code[record.id].tests}
    claims = build_claims(built.episode, record, first.quote_sources(), built.texts, tests)
    assert {claim.kind for claim in claims} == {"recorded_fact", "observation", "attributed_position", "absence", "interpretation"}
    central = next(claim for claim in claims if claim.id == central_claim(built.episode, record, claims))
    assert central.kind == "observation" and central.text.startswith("At the head of pull request 4718 as merged")
    quote = "The authorization header is stripped and causing eventually 401 error."
    attributed = [claim for claim in claims if claim.kind == "attributed_position"]
    match = next(claim for claim in attributed if claim.text.endswith(quote))
    ref = match.refs[0]
    source = built.episode.version(ref.version_id)
    text = built.texts[source.text_sha256]
    assert text[ref.start:ref.end] == quote and ref.sha256 == sha256_text(quote)


def test_segments_skip_code_and_headings_and_keep_a_wrapped_list_item_whole():
    text = "Title\n=====\n\n**Bugfixes**\n\n-   First item wraps\n    onto a second line. (CVE-1)\n\n```python\nx = 1. Y\n```\n"
    spans = [text[start:end] for start, end in segments(text, 0, len(text))]
    assert spans == ["Title", "First item wraps\n    onto a second line.", "(CVE-1)"]




def test_each_later_link_of_the_chain_is_told_as_its_own_event_after_the_correction():
    built = reference()
    pull = next(version for version in built.episode.versions if version.kind == "pull" and version.native_id == "4851")
    later = HistoryEvent(id="ev_later", kind="merged", at=datetime(2019, 3, 1, tzinfo=UTC), at_basis="api_event", subject=pull.id, number=4999, release=None)
    chained = built.episode.model_copy(update={"events": (*built.episode.events, later), "chain": (ChainLink(event="ev_later", trajectory="changed_again"),), "end": "changed_again"})
    family = next(iter(REGISTRY.families.values()))
    laid = SKELETONS[family.skeleton](chained, built.first(), family, built.excerpts[built.first().id], built.texts)
    assert not isinstance(laid, Abstain), laid
    assert told(Reference(**{**built.__dict__, "episode": chained}), laid)[-1] == ("after", "merged", date(2019, 3, 1))
    assert told_kind(chained, later) == "merged, changing that behaviour again without fixing anything"


def test_a_release_section_ends_at_the_next_header_whether_its_date_follows_a_bracket_or_a_dash():
    requests_style = "2.20.1 (2018-11-08)\n- Fixed a bug.\n\n2.20.0 (2018-10-18)\n- Older.\n"
    packaging_style = "26.3 - 2026-08-03\n~~~~\n* Fix tags.\n\n26.2 - 2026-04-24\n~~~~\n* Older.\n\n26.0rc3 - 2026-01-15\n* Candidate.\n"
    start, end = release_section(requests_style, "v2.20.1")
    assert requests_style[start:end].strip() == "2.20.1 (2018-11-08)\n- Fixed a bug."
    start, end = release_section(packaging_style, "26.3")
    assert packaging_style[start:end].strip() == "26.3 - 2026-08-03\n~~~~\n* Fix tags."
    start, end = release_section(packaging_style, "26.2")
    assert packaging_style[start:end].strip() == "26.2 - 2026-04-24\n~~~~\n* Older."


def test_the_held_skeleton_tells_the_merge_and_the_first_release_and_needs_the_newest_change_observed():
    built = reference()
    record = built.first()
    unobserved = built.episode.model_copy(update={"end": "held", "newest": "f" * 40})
    stopped = SKELETONS[HELD.skeleton](unobserved, record, HELD, built.excerpts[record.id], built.texts)
    assert isinstance(stopped, Abstain) and stopped.reason == "unknown"
    newest = next(item.revision for item in built.episode.observations if item.probe_id == built.episode.discriminating[0])
    observed = built.episode.model_copy(update={"end": "held", "newest": newest})
    laid = SKELETONS[HELD.skeleton](observed, record, HELD, built.excerpts[record.id], built.texts)
    assert isinstance(laid, Skeleton)
    assert [(phase, kind) for phase, kind, _ in told(built, laid)] == [("reveal", "merged"), ("after", "released")]
