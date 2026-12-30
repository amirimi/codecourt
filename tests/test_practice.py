import re
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from app.patches import cited_line_keys
from app.practice import (
    FIXTURES,
    OUTCOME_KINDS,
    DiffCitation,
    PracticeError,
    ViewCitation,
    cases,
    find_case,
    find_journey,
    hunks,
    journey_moves,
    language_of,
    load_practice,
    sentence_count,
    source_kind,
    journeys,
)
from tests.support.catalogue import copy_catalogue, curated_cases, curated_journeys


JOURNEY = "cancel-cleanly"
REQUESTS = "requests-credentials"
GO_CONCURRENCY = "what-goroutines-share"
DJANGO_PARSER = "django-message-header-parser"
CACHE = "what-a-cache-shares"
CASES_BY_CONCERN = {
    CACHE: ["tenant-profile-cache", "django-cache-sentinel-header"],
    "what-a-setting-means": [
        "sphinx-12514-intersphinx-handle-the-case-where-intersphinx-cache-limit-is-negati",
        "sphinx-13452-warn-on-all-redirects-if-linkcheck-allowed-redirects-is-an-empty-di",
        "packaging-607-refactor-generic-api-to-use-ext-suffix",
    ],
    "what-a-request-sends": [
        "httpx-866-add-content-length-header-for-empty-bytestream",
        "requests-6644-trim-excess-leading-path-separators",
        "requests-7315-preserve-leading-slashes-in-request-path-url",
    ],
    "forms-a-caller-can-pass": [
        "attrs-759-recursively-evolve-nested-attrs-classes",
        "pydantic-9144-fix-model-construct-with-validation-alias",
        "pydantic-13518-use-constant-time-comparison-for-secretstr-and-secretbytes-types",
        "pydantic-11957-do-not-implicitly-convert-after-model-validators-to-class-methods",
    ],
    "what-a-reader-accepts": [
        "aiohttp-14007-ignore-rsv1-on-websocket-control-frames",
        "requests-4976-fix-for-response-with-utf-8-bom",
    ],
}
RETIRED_JOURNEYS = {
    GO_CONCURRENCY: ["kubernetes-bounded-event-workers", "grpc-close-outside-pool-lock", "prometheus-fresh-label-map", "grpc-go-connections-2"],
    CACHE: ["django-cache-sentinel-header", "tenant-profile-cache"],
    "what-a-setting-means": ["packaging-versions", "sphinx-builds", "sphinx-builds-2"],
    "what-a-request-sends": ["requests-credentials-2", "requests-credentials-3", "httpx-requests"],
    "forms-a-caller-can-pass": ["attrs-classes", "pydantic-models", "pydantic-models-2", "pydantic-models-3"],
    "what-a-reader-accepts": ["requests-credentials-4", "aiohttp-connections"],
}


def test_the_cancellation_journey_holds_five_ordered_cases_from_one_service():
    journey = find_journey(JOURNEY)
    assert journey is not None
    assert [journey.position(case.key) for case in journey.cases] == [1, 2, 3, 4, 5]
    assert len({case.key for case in journey.cases}) == 5
    assert journey.service is not None and journey.service.repository == "example/inference-service"


def test_practice_lists_its_journeys_in_order_and_every_case_folder_once():
    assert [journey.key for journey in journeys()] == [REQUESTS, JOURNEY, DJANGO_PARSER, GO_CONCURRENCY, CACHE, *curated_journeys()]
    keys = [case.key for case in cases()]
    assert keys == [case.key for journey in journeys() for case in journey.cases]
    assert sorted(keys) == sorted(path.name for path in (FIXTURES / "cases").iterdir() if path.is_dir())


def test_every_outcome_a_record_may_hold_has_its_own_label():
    case = find_case(DJANGO_PARSER)
    assert case is not None and case.record is not None
    labels = {outcome: replace(case.record, outcome=outcome).outcome_label for outcome in OUTCOME_KINDS}
    assert labels["revised_before_merge"] == "Revised before merge"
    assert len(set(labels.values())) == len(OUTCOME_KINDS)


def test_the_django_parser_change_is_a_case_alone_in_its_own_journey():
    journey = find_journey(DJANGO_PARSER)
    case = find_case(DJANGO_PARSER)
    assert journey is not None and case is not None
    assert [entry.key for entry in journey.cases] == [DJANGO_PARSER]
    assert case.provenance.kind == "adapted"
    assert case.record is not None


@pytest.mark.parametrize(("key", "held"), CASES_BY_CONCERN.items())
def test_a_journey_grouped_by_concern_orders_its_cases_and_draws_no_service(key, held):
    journey = find_journey(key)
    assert journey is not None
    assert [case.key for case in journey.cases] == held
    assert journey.service is None


def test_the_go_concurrency_journey_orders_five_cases_from_three_repositories():
    journey = find_journey(GO_CONCURRENCY)
    assert journey is not None
    assert [case.key for case in journey.cases] == [
        "prometheus-fresh-label-map",
        "grpc-close-outside-pool-lock",
        "kubernetes-bounded-event-workers",
        "grpc-go-6884-alts-queue-alts-handshakes-once-limit-is-reached-rather-than-droppi",
        "grpc-go-6903-revert-alts-queue-alts-handshakes-once-limit-is-reached-rather-than",
    ]
    assert {case.repository for case in journey.cases} == {"prometheus/client_golang", "grpc/grpc-go", "kubernetes/kubernetes"}
    assert journey.service is None


def test_every_retired_journey_moves_to_one_practice_lists():
    assert journey_moves() == {retired: current for current, keys in RETIRED_JOURNEYS.items() for retired in keys}
    assert all(find_journey(key) is None for key in journey_moves())


def test_go_sources_are_read_as_go():
    assert language_of("prometheus/promhttp/instrument_server.go") == "go"
    assert {case.language for case in cases() if case.files[0]["path"].endswith(".go")} == {"Go"}


def test_every_case_names_the_language_of_its_journey_and_the_repository_of_its_service():
    for journey in journeys():
        assert {case.language for case in journey.cases} == {journey.language}
        if journey.service is not None:
            assert {case.repository for case in journey.cases} == {journey.service.repository}


def test_every_hand_written_case_offers_four_directions_and_a_curated_one_two_to_four_each_with_an_echo():
    curated = curated_cases()
    for case in cases():
        keys = [direction.key for direction in case.directions]
        if case.key in curated:
            assert 2 <= len(keys) <= 4 and {"carry", "keep"} <= set(keys)
        else:
            assert len(keys) == 4
        assert len(set(keys)) == len(keys)
        for direction in case.directions:
            assert direction.label and direction.detail and direction.echo


def test_an_adapted_case_unwinds_through_dated_events_and_an_authored_case_through_one():
    for case in cases():
        assert case.unwind
        assert all(event.sources for event in case.unwind)
        match case.provenance.kind:
            case "adapted":
                dates = [event.date for event in case.unwind]
                assert all(day is not None for day in dates)
                assert dates == sorted(dates)
            case "authored":
                assert len(case.unwind) == 1
                assert case.unwind[0].date is None


def test_every_diff_citation_names_a_line_the_diff_shows_and_every_view_citation_a_line_of_its_view():
    for case in cases():
        shown = cited_line_keys(case.files)
        views = {view.key: view.source.splitlines() for view in case.views}
        for event in case.unwind:
            for cite in event.cites:
                match cite:
                    case DiffCitation():
                        assert (cite.path, cite.side, cite.line) in shown
                    case ViewCitation():
                        assert 1 <= cite.line <= len(views[cite.view])


def test_no_case_carries_a_hint_or_an_answer_key():
    for case in cases():
        document = yaml.safe_load((FIXTURES / "cases" / case.key / "case.yaml").read_text())
        assert "hint" not in document
        assert "answers" not in document


def test_adaptations_link_their_source_and_authored_cases_link_a_reference():
    kinds = {}
    for case in find_journey(JOURNEY).cases:
        provenance = case.provenance
        kinds[case.key] = provenance.kind
        assert provenance.link_url.startswith("https://")
        assert provenance.note
    assert kinds["fire-and-forget-audit"] == "adapted"
    assert kinds["swallowed-cancellation"] == "adapted"
    assert list(kinds.values()).count("authored") == 3


def test_the_requests_journey_adapts_four_real_changes_and_records_what_became_of_each():
    journey = find_journey(REQUESTS)
    assert journey is not None
    assert journey.service is not None and journey.service.repository == "psf/requests"
    outcomes = [case.record.outcome for case in journey.cases if case.record is not None]
    assert outcomes == ["merged", "merged_then_fixed", "merged", "merged_then_reverted"]
    for case in journey.cases:
        assert case.provenance.kind == "adapted"
        assert all(source.url.startswith("https://") for event in case.unwind for source in event.sources)
        assert case.topic and case.lesson and case.area


def test_every_record_names_its_outcome_in_words():
    labels = {case.record.outcome_label for case in cases() if case.record is not None}
    assert "Merged, then fixed" in labels
    assert "Merged, then reverted" in labels


def rewrite(path: Path, change) -> None:
    document = yaml.safe_load(path.read_text())
    change(document)
    path.write_text(yaml.safe_dump(document, sort_keys=False))


def rewrite_case(root: Path, key: str, change) -> None:
    rewrite(root / "cases" / key / "case.yaml", change)


def rewrite_journey(root: Path, key: str, change) -> None:
    rewrite(root / "journeys" / f"{key}.yaml", change)


def test_the_copied_corpus_loads_as_the_fixtures_do(tmp_path):
    root = copy_catalogue(tmp_path)
    assert [journey.key for journey in load_practice(root)] == [journey.key for journey in journeys()]


def refused(tmp_path: Path, key: str, change, message: str) -> None:
    root = copy_catalogue(tmp_path)
    rewrite_case(root, key, change)
    with pytest.raises(PracticeError, match=message):
        load_practice(root)


THREE_SENTENCES = "One sentence. Two sentences. Three sentences."


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda document: document.update(directions=document["directions"][:1]), "two to four directions"),
        (lambda document: document["directions"].append({**document["directions"][0], "key": "extra"}), "two to four directions"),
        (lambda document: document.update(directions=[entry for entry in document["directions"] if entry["key"] != "keep"]), "offer carry and keep"),
        (lambda document: document["directions"][1].update(key=document["directions"][0]["key"]), "repeats a direction key"),
        (lambda document: document["directions"][2].pop("echo"), "echo"),
        (lambda document: document["directions"][0].update(label="x" * 41), "label runs past 40"),
        (lambda document: document["directions"][0].update(detail="x" * 91), "detail runs past 90"),
        (lambda document: document["directions"][0].update(echo="x" * 201), "echo runs past 200"),
        (lambda document: document["directions"][0].update(echo=THREE_SENTENCES), "echo runs past two sentences"),
        (lambda document: next(entry for entry in document["directions"] if entry["key"] == "narrow").update(key="ship"), "carry, narrow, keep or hold"),
    ],
)
def test_a_case_whose_directions_break_a_rule_is_refused(tmp_path, change, message):
    refused(tmp_path, "taskgroup-batch", change, message)


def test_a_case_may_offer_only_carry_and_keep(tmp_path):
    root = copy_catalogue(tmp_path)

    def committed(document):
        document["directions"] = [entry for entry in document["directions"] if entry["key"] in ("carry", "keep")]
        document["taken"] = "carry"

    rewrite_case(root, "taskgroup-batch", committed)
    case = next(case for journey in load_practice(root) for case in journey.cases if case.key == "taskgroup-batch")
    assert [direction.key for direction in case.directions] == ["carry", "keep"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda document: document.update(situation="x" * 121), "situation runs past 120"),
        (lambda document: document.update(situation=THREE_SENTENCES), "situation runs past two sentences"),
        (lambda document: document.update(lesson=THREE_SENTENCES), "lesson runs past two sentences"),
        (lambda document: document.update(context="x" * 401), "context runs past 400"),
        (lambda document: document.update(context=f"{THREE_SENTENCES} Four sentences."), "context runs past three sentences"),
    ],
)
def test_a_case_whose_prose_runs_long_is_refused(tmp_path, change, message):
    refused(tmp_path, "taskgroup-batch", change, message)


def test_a_case_may_hold_a_context_of_three_sentences_and_one_without_has_none(tmp_path):
    root = copy_catalogue(tmp_path)
    rewrite_case(root, "taskgroup-batch", lambda document: document.update(context=THREE_SENTENCES))
    loaded = {case.key: case for journey in load_practice(root) for case in journey.cases}
    assert loaded["taskgroup-batch"].context == THREE_SENTENCES
    assert loaded["shield-keeps-worker"].context is None


@pytest.mark.parametrize(
    ("url", "kind"),
    [
        ("https://github.com/psf/requests/issues/6726", "issue"),
        ("https://github.com/psf/requests/issues/6726#issuecomment-2630592379", "issue"),
        ("https://github.com/psf/requests/pull/4851", "pull_request"),
        ("https://github.com/psf/requests/blob/main/HISTORY.md#2201-2018-11-08", "release_notes"),
        ("https://github.com/aio-libs/aiohttp-sse/releases/tag/v2.2.0", "release_notes"),
        ("https://github.com/psf/requests/security/advisories/GHSA-9hjg-9r4m-mvj7", "advisory"),
        ("https://docs.python.org/3/library/asyncio-task.html#asyncio.shield", "documentation"),
    ],
)
def test_a_source_kind_comes_from_its_url(url, kind):
    assert source_kind(url) == kind


@pytest.mark.parametrize(
    ("case_key", "view_key", "kind"),
    [
        ("shared-ssl-context", "urllib3", "library"),
        ("shared-ssl-context", "caller", "code"),
        ("shared-ssl-context", "requirement", "prose"),
        ("netrc-hostname-lookup", "url", "session"),
        ("redirect-auth-root-uri", "tests", "tests"),
        ("shutdown-before-cleanup", "audit", "code"),
    ],
)
def test_a_view_kind_comes_from_its_path_and_first_line(case_key, view_key, kind):
    found = next(case for case in cases() if case.key == case_key)
    assert next(view for view in found.views if view.key == view_key).kind == kind


def test_every_dated_event_names_what_happened():
    dated = [event for case in cases() for event in case.unwind if event.date is not None]
    assert dated
    assert all(event.kind in ("reviewed", "merged", "released", "broke", "disclosed", "reverted") for event in dated)
    assert any(event.kind == "reviewed" for event in dated)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda document: document["unwind"][0].pop("kind"), "kind"),
        (lambda document: document["unwind"][0].update(kind="happened"), "reviewed, merged, released, broke, disclosed or reverted"),
    ],
)
def test_a_dated_event_without_a_known_kind_is_refused(tmp_path, change, message):
    refused(tmp_path, "shared-ssl-context", change, message)


def test_a_source_label_that_starts_with_read_is_refused(tmp_path):
    refused(tmp_path, "shared-ssl-context", lambda document: document["unwind"][0]["sources"][0].update(label="Read the notes"), "starts with Read")


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("One. Two.", 2),
        ("It calls `asyncio.gather()`. Then it closes.", 2),
        ("Version 2.20.1 shipped. It fixed `e.g. this`.", 2),
        ("Is it shared? Yes. It is.", 3),
    ],
)
def test_sentences_end_at_a_stop_before_a_capital_outside_inline_code(text, count):
    assert sentence_count(text) == count


@pytest.mark.parametrize("field", ["hint", "answers", "question"])
def test_a_case_that_keeps_a_retired_field_is_refused(tmp_path, field):
    refused(tmp_path, "shield-keeps-worker", lambda document: document.update({field: "left behind"}), f"unknown field {field}")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda document: document.update(unwind=[]), "at least one event"),
        (lambda document: document["unwind"][0].pop("date"), "dated"),
        (lambda document: document["unwind"].reverse(), "in date order"),
        (lambda document: document["unwind"][0].update(sources=[]), "at least one source"),
        (lambda document: document["unwind"][0].pop("tab"), "tab"),
        (lambda document: document["unwind"][0].update(title="x" * 61), "title runs past 60"),
        (lambda document: document["unwind"][0].update(text="x" * 321), "text runs past 320"),
        (lambda document: document["unwind"][0].update(text=THREE_SENTENCES), "text runs past two sentences"),
        (lambda document: document["unwind"][0].update(aside="x" * 241), "aside runs past 240"),
        (lambda document: document["unwind"][0].update(aside=THREE_SENTENCES), "aside runs past two sentences"),
    ],
)
def test_an_adapted_case_whose_events_break_a_rule_is_refused(tmp_path, change, message):
    refused(tmp_path, "shared-ssl-context", change, message)


def test_an_authored_case_with_two_events_or_a_dated_event_is_refused(tmp_path):
    def two(document):
        document["unwind"].append(dict(document["unwind"][0]))

    refused(tmp_path / "two", "taskgroup-batch", two, "exactly one event")
    refused(tmp_path / "dated", "taskgroup-batch", lambda document: document["unwind"][0].update(date="2024-01-01"), "undated")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda source: source.update(url="http://example.com/"), "not https"),
        (lambda source: source.update(file="missing.txt"), "no saved source"),
        (lambda source: source.update(quote="Nothing in the release notes says this."), "not found in its saved source"),
        (lambda source: source.update(quote="One. Two. Three."), "more than two sentences"),
        (lambda source: source.update(quote="x" * 321), "runs past 320"),
    ],
)
def test_a_source_that_breaks_a_rule_is_refused(tmp_path, change, message):
    refused(tmp_path, "shared-ssl-context", lambda document: change(document["unwind"][0]["sources"][0]), message)


@pytest.mark.parametrize(
    ("cite", "message"),
    [
        ({"path": "src/requests/adapters.py", "side": "new", "text": "nowhere()"}, "cites text"),
        ({"view": "urllib3", "text": "nowhere()"}, "cites text"),
        ({"view": "secrets", "text": "anything"}, "no code view secrets"),
        ({"view": "requirement", "text": "# Client certificates"}, "no code view requirement"),
    ],
)
def test_a_citation_of_text_the_case_does_not_hold_is_refused(tmp_path, cite, message):
    refused(tmp_path, "shared-ssl-context", lambda document: document["unwind"][0].update(cites=[cite]), message)


def test_a_case_no_journey_lists_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)
    rewrite_journey(root, JOURNEY, lambda document: document["cases"].remove("shutdown-before-cleanup"))
    with pytest.raises(PracticeError, match="No journey lists shutdown-before-cleanup"):
        load_practice(root)


def test_a_case_two_journeys_list_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)
    rewrite_journey(root, REQUESTS, lambda document: document["cases"].append("taskgroup-batch"))
    with pytest.raises(PracticeError, match="taskgroup-batch is listed more than once"):
        load_practice(root)


def test_a_journey_with_a_field_it_does_not_take_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)
    rewrite_journey(root, JOURNEY, lambda document: document.update(next_step={"url": "/journeys"}))
    with pytest.raises(PracticeError, match="cancel-cleanly has the field 'next_step'"):
        load_practice(root)


def test_a_journey_that_lists_a_missing_case_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)
    rewrite_journey(root, JOURNEY, lambda document: document["cases"].append("no-such-case"))
    with pytest.raises(PracticeError, match="no-such-case, which has no case folder"):
        load_practice(root)


@pytest.mark.parametrize(("field", "value", "message"), [("repository", "example/other-service", "two repositories"), ("language", "Go", "two languages")])
def test_a_journey_whose_cases_disagree_on_their_codebase_is_refused(tmp_path, field, value, message):
    root = copy_catalogue(tmp_path)
    rewrite_case(root, "taskgroup-batch", lambda document: document.update({field: value}))
    with pytest.raises(PracticeError, match=message):
        load_practice(root)


def test_a_journey_without_a_service_may_span_repositories(tmp_path):
    root = copy_catalogue(tmp_path)
    rewrite_case(root, "taskgroup-batch", lambda document: document.update(repository="example/other-service"))
    rewrite_journey(root, JOURNEY, lambda document: document.update(service=[]))
    journey = next(journey for journey in load_practice(root) if journey.key == JOURNEY)
    assert journey.service is None
    assert len({case.repository for case in journey.cases}) == 2


@pytest.mark.parametrize(
    ("moved", "message"),
    [
        ({REQUESTS: JOURNEY}, f"moves {REQUESTS}, which it still lists"),
        ({"former": "no-such-journey"}, "moves former to no-such-journey, which it does not list"),
    ],
)
def test_a_move_from_a_listed_journey_or_to_an_unlisted_one_is_refused(tmp_path, moved, message):
    root = copy_catalogue(tmp_path)
    rewrite(root / "journeys.yaml", lambda document: document.update(moved=moved))
    with pytest.raises(PracticeError, match=message):
        load_practice(root)


def test_every_journey_names_its_topics_from_the_vocabulary():
    assert find_journey(JOURNEY).topics == ("python", "asyncio", "concurrency", "error-handling")
    assert find_journey(REQUESTS).topics == ("python", "requests", "http", "http-client", "authentication", "tls")


def test_a_journey_that_names_an_alias_is_refused_with_its_canonical_tag(tmp_path):
    root = copy_catalogue(tmp_path)
    rewrite_journey(root, JOURNEY, lambda document: document["topics"].append("golang"))
    with pytest.raises(PracticeError, match=f"{JOURNEY} names the topic 'golang', whose canonical tag is 'go'"):
        load_practice(root)


def test_a_journey_that_names_a_stop_word_or_a_malformed_tag_is_refused(tmp_path):
    for tag in ("hacktoberfest", "Not A Tag"):
        root = copy_catalogue(tmp_path / tag.replace(" ", "-"))
        rewrite_journey(root, JOURNEY, lambda document: document["topics"].append(tag))
        with pytest.raises(PracticeError, match="which is not a topic tag"):
            load_practice(root)


def test_a_journey_without_topics_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)
    rewrite_journey(root, JOURNEY, lambda document: document.update(topics=[]))
    with pytest.raises(PracticeError, match=f"{JOURNEY} names no topics"):
        load_practice(root)


def test_a_journey_practice_leaves_out_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)
    rewrite(root / "journeys.yaml", lambda document: document["journeys"].remove(JOURNEY))
    with pytest.raises(PracticeError, match=f"journeys.yaml leaves out the journey {JOURNEY}"):
        load_practice(root)


def test_a_journey_practice_names_without_a_file_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)
    rewrite(root / "journeys.yaml", lambda document: document["journeys"].append("no-such-journey"))
    with pytest.raises(PracticeError, match="no-such-journey, which has no journey file"):
        load_practice(root)


@pytest.mark.parametrize("key", [JOURNEY, REQUESTS])
def test_every_service_part_shows_a_line_of_code_in_place_of_a_role(key):
    document = yaml.safe_load((FIXTURES / "journeys" / f"{key}.yaml").read_text())
    assert len(document["service"]) == 4
    assert all(set(part) == {"name", "signature"} for part in document["service"])
    assert [part.signature for part in find_journey(key).service.parts] == [part["signature"] for part in document["service"]]


def test_a_signature_no_case_shows_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)
    rewrite_journey(root, JOURNEY, lambda document: document["service"][2].update(signature="class ModelWorker:"))
    with pytest.raises(PracticeError, match="worker"):
        load_practice(root)


def test_an_adaptation_links_the_files_its_pull_request_changed():
    adapted = [case for case in cases() if case.provenance.kind == "adapted"]
    assert len([case for case in adapted if case.key not in curated_cases()]) == 11
    for case in adapted:
        assert re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+/files", case.provenance.link_url)
        assert case.provenance.link_label.endswith(" · Files changed")


def test_an_adaptation_of_anything_but_a_pull_request_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)

    def commit(document):
        document["provenance"]["source_url"] = "https://github.com/marimo-team/marimo/commit/abc123"

    rewrite_case(root, "fire-and-forget-audit", commit)
    with pytest.raises(PracticeError, match="pull request"):
        load_practice(root)


def test_an_unknown_provenance_kind_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)

    def historical(document):
        document["provenance"]["kind"] = "incident"

    rewrite_case(root, "shield-keeps-worker", historical)
    with pytest.raises(PracticeError, match="provenance"):
        load_practice(root)


def test_an_adapted_case_without_a_record_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)
    rewrite_case(root, "fire-and-forget-audit", lambda document: document.pop("record"))
    with pytest.raises(PracticeError, match="history record"):
        load_practice(root)


def test_an_authored_case_with_a_record_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)
    record = yaml.safe_load((root / "cases" / "fire-and-forget-audit" / "case.yaml").read_text())["record"]
    rewrite_case(root, "shield-keeps-worker", lambda document: document.update(record=record))
    with pytest.raises(PracticeError, match="history record"):
        load_practice(root)


def test_a_record_with_a_short_commit_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)
    rewrite_case(root, "fire-and-forget-audit", lambda document: document["record"].update(reviewed="a7caf33"))
    with pytest.raises(PracticeError, match="40-character reviewed commit"):
        load_practice(root)


def test_an_unknown_outcome_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)
    rewrite_case(root, "fire-and-forget-audit", lambda document: document["record"].update(outcome="shipped"))
    with pytest.raises(PracticeError, match="records outcome"):
        load_practice(root)


def test_every_drawing_marks_nothing_failing_before_the_call_and_keeps_its_scenes_short():
    illustrated = [case.illustration for case in cases() if case.illustration is not None]
    assert illustrated
    for illustration in illustrated:
        assert [scene.when for scene in illustration.scenes][:2] == ["before_call", "before_call"]
        assert sum(scene.when == "after_call" for scene in illustration.scenes) <= 1
        assert all(1 <= len(scene.steps) <= 6 for scene in illustration.scenes)
        assert all(not step.warn for scene in illustration.scenes if scene.when == "before_call" for step in scene.steps)


def test_the_shared_context_certificate_scene_waits_for_the_call():
    illustration = next(case.illustration for case in cases() if case.key == "shared-ssl-context")
    assert illustration is not None
    assert [(scene.key, scene.when) for scene in illustration.scenes] == [
        ("before", "before_call"),
        ("after", "before_call"),
        ("certificate", "after_call"),
    ]
    case = next(case for case in cases() if case.key == "shared-ssl-context")
    assert [event.scene for event in case.unwind] == [None, None, "certificate", None]
    assert "client.pem" not in illustration.drawing.before_call


def scenes_of(document: dict) -> list[dict]:
    return document["illustration"]["scenes"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda document: scenes_of(document)[0]["steps"][0].update(lit=["nowhere"]), "no part nowhere"),
        (lambda document: scenes_of(document)[1].update(hide=["nowhere"]), "no part nowhere"),
        (lambda document: scenes_of(document)[0]["steps"][0].update(warn=["server"]), "marks a part failing before the call"),
        (lambda document: scenes_of(document)[0]["steps"][0].update(lit=["r1-cert"]), "after-call part r1-cert"),
        (lambda document: scenes_of(document)[0].update(steps=scenes_of(document)[0]["steps"] * 3), "one to six steps"),
        (lambda document: scenes_of(document)[0]["steps"][0].pop("cite"), "cite"),
        (lambda document: scenes_of(document)[0]["steps"][0].update(title="x" * 61), "title runs past 60"),
        (lambda document: scenes_of(document)[0]["steps"][0].update(text="x" * 161), "text runs past 160"),
        (lambda document: scenes_of(document)[0]["steps"][0].update(text=THREE_SENTENCES), "text runs past two sentences"),
        (lambda document: scenes_of(document)[1].update(key="before"), "repeats a scene key"),
        (lambda document: scenes_of(document)[2].update(when="later"), "before_call or after_call"),
        (lambda document: document["illustration"].update(scenes=scenes_of(document)[2:]), "before-call scene"),
        (lambda document: document["unwind"][2].pop("scene"), "no event shows"),
        (lambda document: document["unwind"][3].update(scene="certificate"), "more than one event"),
        (lambda document: document["unwind"][2].update(scene="before"), "no after-call scene before"),
        (lambda document: document["illustration"].update(file="missing.svg"), "no drawing"),
    ],
)
def test_an_illustration_that_breaks_a_rule_is_refused(tmp_path, change, message):
    refused(tmp_path, "shared-ssl-context", change, message)


def test_a_drawing_with_a_script_is_refused(tmp_path):
    root = copy_catalogue(tmp_path)
    path = root / "cases" / "shared-ssl-context" / "illustration.svg"
    path.write_text(path.read_text().replace("</svg>", "<script>alert(1)</script></svg>"))
    with pytest.raises(PracticeError, match="element script"):
        load_practice(root)


def scene_without_a_drawing(document: dict) -> None:
    document.pop("illustration", None)
    for event in document["unwind"]:
        event.pop("scene", None)
    document["unwind"][0]["scene"] = "certificate"


def test_an_event_scene_in_a_case_with_no_illustration_is_refused(tmp_path):
    refused(tmp_path, "redirect-auth-root-uri", scene_without_a_drawing, "no illustration")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda document: document.pop("taken"), "names no taken direction"),
        (lambda document: document.update(taken="merge"), "none of its directions"),
    ],
)
def test_a_case_without_a_direction_taken_is_refused(tmp_path, change, message):
    refused(tmp_path, "shared-ssl-context", change, message)


def test_every_case_names_the_direction_taken():
    assert {case.key: case.taken.key for case in cases()}["kubernetes-bounded-event-workers"] == "keep"
    assert all(case.direction(case.taken.key) is not None for case in cases())


def test_a_case_diff_spans_both_versions_whole_so_a_distant_signature_reaches_the_page():
    before = "def define(\n    maybe_cls=None,\n):\n" + "".join(f"    step_{index}()\n" for index in range(20)) + "    return 1\n"
    after = before.replace("    return 1\n", "    return 2\n")
    diff = hunks("attr/_next_gen.py", before, after)
    assert diff.splitlines()[0] == "@@ -1,24 +1,24 @@"
    assert " def define(" in diff.splitlines()
