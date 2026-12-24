"""Write: the hand-built pair, rendered and written into a scratch copy of the fixtures from which the two hand-written
redirect cases were removed, passes CodeCourt's fixture check, and writing twice changes nothing. With the hand-written
cases present, K1 drops both. A track CodeCourt's `main` holds is closed, so new cases start `<key>-2` and the track on
`main` keeps its bytes. A key `main` retired stays closed too. Placement fills a track to eight and continues in the next one, and a missing track is created
with its `service` and its `journeys.yaml` entry."""

from __future__ import annotations

from pathlib import Path

import yaml

from curator.adapters.codecourt_case import catalogue
from curator.adapters.codecourt_contract import Checkout
from curator.domain.contracts import ZERO_USAGE, Bundle, CaseDraft
from curator.domain.families import LINEAGE
from curator.domain.profile import Profile, TrackProfile
from curator.services.evaluate import signals
from curator.services.write import closed_tracks, place, published_tracks, write, write_case
from tests.acceptance import edits
from tests.acceptance.edits import Run
from tests.acceptance.fixture_tree import HAND_WRITTEN_PAIR, adapter, scratch_tree
from tests.acceptance.pair import Journey, pair

PAIR = pair()


def bundle_for(journey: Journey, draft: CaseDraft) -> Bundle:
    evidence, plan = journey.evidence, journey.composition.plan
    episode = evidence.episode
    return Bundle(
        rulebook=4,
        family=plan.family,
        case=draft.key,
        function="src/requests/sessions.py::SessionRedirectMixin.should_strip_auth",
        revision=1,
        plan=plan,
        adapter=draft.adapter,
        cuts=episode.cuts,
        versions=episode.versions,
        excerpts=evidence.excerpts,
        relationships=episode.relationships,
        events=episode.events,
        probes=episode.probes,
        observations=episode.observations,
        attribution=episode.attribution,
        claims=evidence.claims,
        gates=(),
        review=journey.composition.findings,
        quality=signals(plan, evidence),
        flags=(),
        usage=ZERO_USAGE,
        model="anthropic/claude-sonnet-5.5",
        horizon=episode.horizon,
    )


def episode_cases(codecourt: Checkout, profile: Profile) -> tuple[tuple[CaseDraft, Bundle], ...]:
    case = adapter(codecourt, profile, Path("python"))
    written = []
    for journey in (PAIR.first,):
        draft = case.render(journey.composition.plan, journey.evidence)
        assert isinstance(draft, CaseDraft)
        written.append((draft, bundle_for(journey, draft)))
    return tuple(written)


def snapshot(tree: Path) -> dict[str, bytes]:
    return {str(path.relative_to(tree)): path.read_bytes() for path in sorted(tree.rglob("*")) if path.is_file()}


def test_the_pair_written_into_the_fixtures_passes_check_fixtures_and_writing_twice_changes_nothing(tmp_path, requests_profile, codecourt, codecourt_python):
    tree = scratch_tree(codecourt, tmp_path, HAND_WRITTEN_PAIR)
    cases = episode_cases(codecourt, requests_profile)
    closed = published_tracks(codecourt.fixtures())
    assert write(cases, tree, requests_profile, closed) == "requests-credentials-2"
    track = yaml.safe_load((tree / "journeys" / "requests-credentials-2.yaml").read_text())
    assert track["cases"] == [draft.key for draft, _ in cases]
    assert (tree / "cases" / cases[0][0].key / "evidence" / "bundle.json").is_file()
    written = yaml.safe_load((tree / "cases" / cases[0][0].key / "case.yaml").read_text())
    assert written["taken"] == "carry"
    fixtures = adapter(codecourt, requests_profile, codecourt_python).check_fixtures(tree)
    assert fixtures.passed, fixtures.detail
    before = snapshot(tree)
    write(cases, tree, requests_profile, closed)
    assert snapshot(tree) == before


def test_a_track_on_main_keeps_its_bytes_when_new_cases_are_written(tmp_path, requests_profile, codecourt):
    tree = scratch_tree(codecourt, tmp_path, ())
    before = (tree / "journeys" / "requests-credentials.yaml").read_bytes()
    cases = episode_cases(codecourt, requests_profile)
    renamed = tuple((draft.model_copy(update={"key": f"{draft.key}-new"}), bundle.model_copy(update={"case": f"{draft.key}-new"})) for draft, bundle in cases)
    assert write(renamed, tree, requests_profile, published_tracks(codecourt.fixtures())) == "requests-credentials-2"
    assert (tree / "journeys" / "requests-credentials.yaml").read_bytes() == before


def test_each_written_case_passes_its_evidence_check_against_the_real_harness(tmp_path, requests_profile, codecourt, codecourt_python):
    tree = scratch_tree(codecourt, tmp_path, HAND_WRITTEN_PAIR)
    write(episode_cases(codecourt, requests_profile), tree, requests_profile, published_tracks(codecourt.fixtures()))
    result = adapter(codecourt, requests_profile, codecourt_python).check_evidence(tree)
    assert result.passed, result.detail


def test_with_the_hand_written_cases_present_k1_drops_the_journey(tmp_path, policy, limits, codecourt):
    tree = scratch_tree(codecourt, tmp_path, ())
    found = edits.results(Run(journey=PAIR.first, family=LINEAGE, catalogue=catalogue(tree), passed=frozenset()), policy, limits)
    assert not edits.gate(found, "K1").passed


def test_a_full_track_continues_in_a_second_track_that_speaks_of_its_own_cases(tmp_path, requests_profile, codecourt):
    tree = scratch_tree(codecourt, tmp_path, HAND_WRITTEN_PAIR)
    cases = episode_cases(codecourt, requests_profile)
    for draft, bundle in cases:
        write_case(draft, bundle, tree)
    path = tree / "journeys" / "requests-credentials.yaml"
    document = yaml.safe_load(path.read_text())
    document["cases"] = [f"case-{index}" for index in range(8)]
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    keys = tuple(draft.key for draft, _ in cases)
    assert place(tree, requests_profile, keys, ("requests/sessions.py",), frozenset()) == "requests-credentials-2"
    second = yaml.safe_load((tree / "journeys" / "requests-credentials-2.yaml").read_text())
    first = yaml.safe_load((tree / "cases" / keys[0] / "case.yaml").read_text())
    assert second["title"] == f"requests: {first['topic']}"
    assert second["introduction"] == first["situation"]
    assert second["cases"] == list(keys)
    assert second["topics"] == [*requests_profile.tracks[0].topics, "authentication"]
    assert yaml.safe_load((tree / "journeys.yaml").read_text())["journeys"][-1] == "requests-credentials-2"


def test_a_missing_track_is_created_with_its_service_and_listed_in_practice(tmp_path, requests_profile, codecourt, codecourt_python):
    redirects = TrackProfile(
        key="requests-redirects",
        paths=("requests/sessions.py",),
        topics=("python", "requests", "http"),
        themes={},
    )
    profile = requests_profile.model_copy(update={"tracks": (redirects, *requests_profile.tracks)})
    tree = scratch_tree(codecourt, tmp_path, ())
    assert write(episode_cases(codecourt, profile), tree, profile, published_tracks(codecourt.fixtures())) == "requests-redirects"
    created = yaml.safe_load((tree / "journeys" / "requests-redirects.yaml").read_text())
    assert 1 <= len(created["service"]) <= 4
    assert all(part["signature"].startswith("def ") for part in created["service"])
    assert yaml.safe_load((tree / "journeys.yaml").read_text())["journeys"][-1] == "requests-redirects"
    fixtures = adapter(codecourt, profile, codecourt_python).check_fixtures(tree)
    assert fixtures.passed, fixtures.detail


def test_a_retired_track_stays_closed_and_its_move_survives_the_next_track(tmp_path, requests_profile, codecourt, codecourt_python):
    tree = scratch_tree(codecourt, tmp_path, HAND_WRITTEN_PAIR)
    listing = tree / "journeys.yaml"
    moved = {"requests-credentials-2": "requests-credentials"}
    listing.write_text(yaml.safe_dump({**yaml.safe_load(listing.read_text()), "moved": moved}, sort_keys=False))
    closed = closed_tracks(tree)
    assert published_tracks(tree) == closed - {"requests-credentials-2"}
    assert write(episode_cases(codecourt, requests_profile), tree, requests_profile, closed) == "requests-credentials-3"
    listed = yaml.safe_load(listing.read_text())
    assert listed["moved"] == moved
    assert listed["journeys"][-1] == "requests-credentials-3"
    fixtures = adapter(codecourt, requests_profile, codecourt_python).check_fixtures(tree)
    assert fixtures.passed, fixtures.detail
