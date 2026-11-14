"""The skeletons give section 15's beats for the reference episode, and the claims are those section 9 tabulates."""

from datetime import UTC, date

from curator.domain.claims import build_claims, central_claim, segments
from curator.domain.contracts import sha256_text
from curator.domain.families import REGISTRY
from curator.domain.outcome import Abstain
from curator.domain.plan import SKELETONS, Skeleton
from tests.reference_episode import Reference, Repair, reference, repair


def skeletons(built: Reference) -> tuple[Skeleton, Skeleton]:
    found = []
    pair = (REGISTRY.get("F1"), REGISTRY.get("F2"))
    for family, record in zip(pair, built.episode.cuts, strict=True):
        assert family is not None
        laid = SKELETONS[family.skeleton](built.episode, record, family, built.excerpts[record.id], built.texts)
        assert not isinstance(laid, Abstain), laid
        found.append(laid)
    return found[0], found[1]


def told(built: Reference, laid: Skeleton) -> list[tuple[str, str, date]]:
    beats = []
    for beat in laid.told():
        event = built.episode.event(beat.event or "")
        assert event is not None
        beats.append((beat.phase, event.kind, event.at.astimezone(UTC).date()))
    return beats


def test_the_introducing_change_reveals_its_release_then_tells_the_report_and_the_fix_release():
    built = reference()
    first, _ = skeletons(built)
    assert [beat.phase for beat in first.beats] == ["entry", "explore", "decide", "reveal", "after", "after"]
    assert told(built, first) == [
        ("reveal", "released", date(2018, 10, 18)),
        ("after", "reported", date(2018, 10, 29)),
        ("after", "released", date(2018, 11, 8)),
    ]
    assert [beat.cites_executed for beat in first.told()] == [False, True, False]


def test_the_correction_reveals_its_merge_then_its_release():
    built = reference()
    _, second = skeletons(built)
    assert told(built, second) == [("reveal", "merged", date(2018, 10, 29)), ("after", "released", date(2018, 11, 8))]
    assert second.roles == ("accept", "accept_narrower", "keep_existing", "defer")


def test_code_is_disclosed_at_entry_views_on_request_and_events_after_the_decision():
    built = reference()
    first, _ = skeletons(built)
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
    first, second = skeletons(built)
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


def test_the_correction_has_no_absence_claim_because_its_tests_pass_the_arguments():
    built = reference()
    _, second = skeletons(built)
    record = built.second()
    tests = {path: built.code[record.id].blob(path, record.code.reviewed) or "" for path in built.code[record.id].tests}
    claims = build_claims(built.episode, record, second.quote_sources(), built.texts, tests)
    assert "absence" not in {claim.kind for claim in claims}


def test_segments_skip_code_and_headings_and_keep_a_wrapped_list_item_whole():
    text = "Title\n=====\n\n**Bugfixes**\n\n-   First item wraps\n    onto a second line. (CVE-1)\n\n```python\nx = 1. Y\n```\n"
    spans = [text[start:end] for start, end in segments(text, 0, len(text))]
    assert spans == ["Title", "First item wraps\n    onto a second line.", "(CVE-1)"]


def repair_laid(found: Repair) -> Skeleton | Abstain:
    family = REGISTRY.get("F3")
    assert family is not None
    return SKELETONS[family.skeleton](found.episode, found.cut, family, found.excerpts, found.texts)


def with_basis(found: Repair, kind: str, native_id: str) -> Repair:
    versions = tuple(
        version.model_copy(update={"availability_basis": "unknown"}) if (version.kind, version.native_id) == (kind, native_id) else version
        for version in found.episode.versions
    )
    return Repair(episode=found.episode.model_copy(update={"versions": versions}), cut=found.cut, code=found.code, excerpts=found.excerpts, texts=found.texts)


def test_the_repair_opens_with_the_report_against_its_own_base_then_reveals_the_merge_and_the_release():
    found = repair()
    assert found.cut.code is not None and found.cut.code.teaching_base == found.cut.code.base and found.cut.prerequisite is None
    laid = repair_laid(found)
    assert not isinstance(laid, Abstain), laid
    quote = laid.entry_quotes[0]
    version = found.episode.version(quote.version_id)
    assert version is not None and (version.kind, version.native_id) == ("issue", "4850")
    entry = laid.beats[0]
    opening = next(exhibit for exhibit in laid.exhibits if exhibit.id == entry.exhibits[0])
    assert (opening.kind, opening.disclose, opening.ref) == ("quote", "entry", quote.sha256)
    assert [beat.phase for beat in laid.beats] == ["entry", "explore", "decide", "reveal", "after"]
    events = [(beat.phase, found.episode.event(beat.event or "").kind) for beat in laid.told()]
    assert events == [("reveal", "merged"), ("after", "released")]


def test_without_an_admissible_issue_the_repair_quotes_the_fix_description():
    laid = repair_laid(with_basis(repair(), "issue", "4850"))
    assert not isinstance(laid, Abstain), laid
    assert laid.entry_quotes[0].version_id == repair().cut.subject


def test_with_neither_admissible_the_repair_stops_with_no_admissible_report():
    found = repair()
    subject = found.episode.version(found.cut.subject)
    assert subject is not None
    stopped = repair_laid(with_basis(with_basis(found, "issue", "4850"), subject.kind, subject.native_id))
    assert isinstance(stopped, Abstain) and stopped.reason == "no_admissible_report"
