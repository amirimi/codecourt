import re
from pathlib import Path

import pytest
import yaml

from app.patches import cited_line_keys
from app.tracks import FIXTURES, TrackError, find_track, load_track, tracks


TRACK = "cancel-cleanly"
REQUESTS = "requests-credentials"


def test_the_cancellation_track_holds_five_ordered_cases_from_one_service():
    track = find_track(TRACK)
    assert track is not None
    assert [case.position for case in track.cases] == [1, 2, 3, 4, 5]
    assert len({case.key for case in track.cases}) == 5
    assert track.repository == "example/inference-service"
    assert track.next_step.url.startswith("/investigate/")


def every_case():
    return [case for track in tracks() for case in track.cases]


def test_every_case_has_three_answers_and_exactly_one_is_correct():
    for case in every_case():
        assert len(case.answers) == 3
        assert sum(answer.correct for answer in case.answers) == 1


@pytest.mark.parametrize("key", [TRACK, REQUESTS])
def test_the_answer_key_is_not_always_the_same_position_or_decision(key):
    cases = find_track(key).cases
    positions = {next(index for index, answer in enumerate(case.answers) if answer.correct) for case in cases}
    assert len(positions) > 1
    assert any(case.correct_answer.label.startswith("Approve") for case in cases)


def test_every_citation_names_a_line_the_diff_shows():
    for case in every_case():
        shown = cited_line_keys(case.files)
        for answer in case.answers:
            assert answer.cites
            for cite in answer.cites:
                assert (cite.path, cite.side, cite.line) in shown


def test_adaptations_link_their_source_and_authored_cases_link_a_reference():
    kinds = {}
    for case in find_track(TRACK).cases:
        provenance = case.provenance
        kinds[case.key] = provenance.kind
        assert provenance.link_url.startswith("https://")
        assert provenance.note
    assert kinds["fire-and-forget-audit"] == "adapted"
    assert kinds["swallowed-cancellation"] == "adapted"
    assert list(kinds.values()).count("authored") == 3


def test_the_requests_track_adapts_four_real_changes_and_records_what_became_of_each():
    track = find_track(REQUESTS)
    assert track is not None
    assert track.repository == "psf/requests"
    outcomes = [case.record.outcome for case in track.cases if case.record is not None]
    assert outcomes == ["merged", "merged_then_fixed", "merged", "merged_then_reverted"]
    for case in track.cases:
        assert case.provenance.kind == "adapted"
        assert case.record.evidence
        assert all(link.url.startswith("https://") for link in case.record.evidence)
        assert case.topic and case.lesson and case.area


def test_every_record_names_its_outcome_in_words():
    labels = {case.record.outcome_label for case in every_case() if case.record is not None}
    assert "Merged, then fixed" in labels
    assert "Merged, then reverted" in labels


def test_case_keys_are_unique_across_tracks():
    keys = [case.key for track in tracks() for case in track.cases]
    assert len(keys) == len(set(keys))


def copy_track(tmp_path: Path) -> Path:
    source = FIXTURES / TRACK
    target = tmp_path / TRACK
    for path in source.rglob("*"):
        if path.is_file():
            destination = target / path.relative_to(source)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(path.read_text())
    return target


def rewrite_case(directory: Path, key: str, change) -> None:
    path = directory / key / "case.yaml"
    document = yaml.safe_load(path.read_text())
    change(document)
    path.write_text(yaml.safe_dump(document, sort_keys=False))


def test_a_case_with_two_correct_answers_is_refused(tmp_path):
    directory = copy_track(tmp_path)

    def two_correct(document):
        document["answers"][1]["correct"] = True
        document["answers"][2]["correct"] = True

    rewrite_case(directory, "taskgroup-batch", two_correct)
    with pytest.raises(TrackError, match="exactly one correct answer"):
        load_track(directory)


def test_a_citation_of_text_the_diff_does_not_hold_is_refused(tmp_path):
    directory = copy_track(tmp_path)

    def stray(document):
        document["answers"][0]["cites"] = [{"path": "service/inference.py", "side": "new", "text": "nowhere()"}]

    rewrite_case(directory, "shield-keeps-worker", stray)
    with pytest.raises(TrackError, match="cites text"):
        load_track(directory)


@pytest.mark.parametrize("key", [TRACK, REQUESTS])
def test_every_service_part_shows_a_line_of_code_in_place_of_a_role(key):
    document = yaml.safe_load((FIXTURES / key / "track.yaml").read_text())
    assert len(document["service"]) == 4
    assert all(set(part) == {"name", "signature"} for part in document["service"])
    assert [part.signature for part in find_track(key).service] == [part["signature"] for part in document["service"]]


def test_a_signature_no_case_shows_is_refused(tmp_path):
    directory = copy_track(tmp_path)
    path = directory / "track.yaml"
    document = yaml.safe_load(path.read_text())
    document["service"][2]["signature"] = "class ModelWorker:"
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    with pytest.raises(TrackError, match="worker"):
        load_track(directory)


def test_an_adaptation_links_the_files_its_pull_request_changed():
    adapted = [case for track in tracks() for case in track.cases if case.provenance.kind == "adapted"]
    assert len(adapted) == 6
    for case in adapted:
        assert re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+/files", case.provenance.link_url)
        assert case.provenance.link_label.endswith(" · Files changed")


def test_an_adaptation_of_anything_but_a_pull_request_is_refused(tmp_path):
    directory = copy_track(tmp_path)

    def commit(document):
        document["provenance"]["source_url"] = "https://github.com/marimo-team/marimo/commit/abc123"

    rewrite_case(directory, "fire-and-forget-audit", commit)
    with pytest.raises(TrackError, match="pull request"):
        load_track(directory)


def test_an_unknown_provenance_kind_is_refused(tmp_path):
    directory = copy_track(tmp_path)

    def historical(document):
        document["provenance"]["kind"] = "incident"

    rewrite_case(directory, "shield-keeps-worker", historical)
    with pytest.raises(TrackError, match="provenance"):
        load_track(directory)


def test_an_adapted_case_without_a_record_is_refused(tmp_path):
    directory = copy_track(tmp_path)
    rewrite_case(directory, "fire-and-forget-audit", lambda document: document.pop("record"))
    with pytest.raises(TrackError, match="history record"):
        load_track(directory)


def test_an_authored_case_with_a_record_is_refused(tmp_path):
    directory = copy_track(tmp_path)
    record = yaml.safe_load((directory / "fire-and-forget-audit" / "case.yaml").read_text())["record"]
    rewrite_case(directory, "shield-keeps-worker", lambda document: document.update(record=record))
    with pytest.raises(TrackError, match="history record"):
        load_track(directory)


def test_a_record_with_a_short_commit_is_refused(tmp_path):
    directory = copy_track(tmp_path)
    rewrite_case(directory, "fire-and-forget-audit", lambda document: document["record"].update(reviewed="a7caf33"))
    with pytest.raises(TrackError, match="40-character reviewed commit"):
        load_track(directory)


def test_an_unknown_outcome_is_refused(tmp_path):
    directory = copy_track(tmp_path)
    rewrite_case(directory, "fire-and-forget-audit", lambda document: document["record"].update(outcome="shipped"))
    with pytest.raises(TrackError, match="records outcome"):
        load_track(directory)
