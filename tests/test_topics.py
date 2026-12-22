"""Topics from repository tags: normalising tags through aliases and stop words, the two-year window, points that
age with a repository's last push and scale with how common a topic is on GitHub, the floor below which a tag is never
suggested, the main list and the collapsed rest, and filling the list with the tags journeys use."""

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone

import pytest

from app.topics import (
    CANDIDATE_CAP,
    PRESELECTED,
    Candidates,
    RepositorySignals,
    TagTable,
    canonical,
    candidates,
    counting_order,
    dependency_topic,
    is_canonical,
    keep_chosen,
    label,
    language_tag,
    recency,
    repository_signals,
    tag_points,
    tag_table,
    weight,
    weighted,
)

NOW = datetime(2026, 11, 2, tzinfo=timezone.utc)
TABLE = TagTable(
    names={
        "go": "Go",
        "python": "Python",
        "cpp": "C++",
        "machine-learning": "Machine learning",
        "fastapi": "FastAPI",
        "django": "Django",
        "react": "React",
        "spring-boot": "Spring Boot",
        "gin": "Gin",
    },
    aliases={"golang": "go", "python3": "python", "cplusplus": "cpp", "ml": "machine-learning", "rate-limiter": "rate-limiting"},
    languages={"C++": "cpp"},
    stop_words=frozenset({"oss", "good-first-issue"}),
    stop_prefixes=("hacktoberfest",),
)
JOURNEYS = (("python", "asyncio", "concurrency"), ("python", "requests", "tls"))


def repository(language: str | None, *tags: str, days_ago: int = 10, uses: tuple[str, ...] = ()) -> RepositorySignals:
    return RepositorySignals(
        language=language, topics=frozenset(tags), pushed_at=NOW - timedelta(days=days_ago), dependencies=frozenset(uses)
    )


def tags(offered) -> list[str]:
    return [entry.tag for entry in offered]


def offer(snapshot: Sequence[RepositorySignals], counts: Mapping[str, int] | None = None) -> Candidates:
    """The candidates for a snapshot. Without `counts`, every tag counts as a mainstream topic of full weight."""
    points = tag_points(TABLE, snapshot, NOW)
    if counts is None:
        counts = {tag: 1_000_000 for tag in points.points}
    return candidates(TABLE, points, JOURNEYS, counts)


def group(offered: Candidates, name: str) -> list[str]:
    return [entry.tag for entry in offered.topics if entry.group == name]


def test_a_tag_is_lowercased_folded_through_its_alias_and_dropped_when_it_says_nothing():
    assert canonical(TABLE, "Golang") == "go"
    assert canonical(TABLE, "python3") == "python"
    assert canonical(TABLE, "rate-limiting") == "rate-limiting"
    assert canonical(TABLE, "oss") is None
    assert canonical(TABLE, "hacktoberfest2023") is None
    assert canonical(TABLE, "not a tag") is None


def test_a_language_becomes_a_tag_through_the_same_table():
    assert language_tag(TABLE, "Python") == "python"
    assert language_tag(TABLE, "C++") == "cpp"
    assert language_tag(TABLE, "Jupyter Notebook") == "jupyter-notebook"


def test_only_a_canonical_tag_is_canonical():
    assert is_canonical(TABLE, "go")
    assert is_canonical(TABLE, "rate-limiting")
    assert not is_canonical(TABLE, "golang")
    assert not is_canonical(TABLE, "Go")
    assert not is_canonical(TABLE, "oss")


def test_a_label_is_githubs_display_name_or_else_the_tag():
    assert label(TABLE, "cpp") == "C++"
    assert label(TABLE, "llm-gateway") == "llm-gateway"


def test_snapshot_rows_become_signals_with_their_last_push():
    rows = [
        {"name": "service", "language": "Python", "topics": ["asyncio"], "pushed_at": "2026-10-01T10:00:00Z", "dependencies": ["fastapi"]},
        {"name": "notes", "language": None, "topics": "not-a-list", "pushed_at": None},
    ]
    assert repository_signals(rows) == (
        RepositorySignals(
            language="Python",
            topics=frozenset({"asyncio"}),
            pushed_at=datetime(2026, 10, 1, 10, tzinfo=timezone.utc),
            dependencies=frozenset({"fastapi"}),
        ),
        RepositorySignals(language=None, topics=frozenset(), pushed_at=None),
    )


def test_tags_rank_by_their_points_then_by_the_latest_push_then_by_name():
    snapshot = (
        repository("Python", "llm", days_ago=5),
        repository("Go", "golang", "rate-limiter", days_ago=20),
        repository("Python", "llm", "ml", days_ago=40),
    )
    offered = offer(snapshot)
    mine = [entry.tag for entry in offered.topics if entry.group == "repositories"]
    assert mine == ["llm", "python", "go", "rate-limiting", "machine-learning"]
    assert offered.source == "github"


def test_one_repository_carrying_a_tag_twice_counts_once():
    offered = offer((repository("Python", "python", "python3"), repository("Go", days_ago=30)))
    assert tags(offered.topics)[:2] == ["python", "go"]


def test_a_repository_pushed_more_than_two_years_ago_or_never_counts_for_nothing():
    snapshot = (
        repository("Go", "grpc", days_ago=731),
        repository("Python", days_ago=729),
        RepositorySignals(language="Rust", topics=frozenset(), pushed_at=None),
    )
    assert group(offer(snapshot), "repositories") == ["python"]


def test_the_strongest_five_start_selected():
    snapshot = tuple(repository(None, *[f"tag-{index}" for index in range(count)]) for count in range(1, 9))
    offered = offer(snapshot)
    assert len(offered.preselected) == PRESELECTED
    assert offered.preselected == tuple(tags(offered.topics)[:PRESELECTED])


def test_tags_that_journeys_use_fill_the_list_and_never_repeat_a_repository_tag():
    offered = offer((repository("Python", "llm"),))
    assert [(entry.tag, entry.group) for entry in offered.topics] == [
        ("llm", "repositories"),
        ("python", "repositories"),
        ("asyncio", "codecourt"),
        ("concurrency", "codecourt"),
        ("requests", "codecourt"),
        ("tls", "codecourt"),
    ]


def test_without_a_snapshot_only_the_tags_journeys_use_are_offered_and_none_start_selected():
    offered = offer(())
    assert tags(offered.topics) == ["python", "asyncio", "concurrency", "requests", "tls"]
    assert {entry.group for entry in offered.topics} == {"codecourt"}
    assert offered.preselected == ()
    assert offered.source == "codecourt"


def test_the_main_list_holds_the_cap_and_the_rest_wait_under_more_with_no_room_for_codecourt():
    names = [f"tag-{index:02}" for index in range(CANDIDATE_CAP + 10)]
    offered = offer((repository(None, *names),))
    assert group(offered, "repositories") == names[:CANDIDATE_CAP]
    assert group(offered, "more") == names[CANDIDATE_CAP:]
    assert group(offered, "codecourt") == []


def test_saved_tags_keep_their_groups_and_those_no_longer_offered_come_last_under_added():
    names = [f"tag-{index:02}" for index in range(CANDIDATE_CAP + 2)]
    kept = keep_chosen(TABLE, offer((repository(None, *names),)), frozenset({"tag-31", "kubernetes"}))
    assert [(entry.tag, entry.group) for entry in kept][-3:] == [("tag-30", "more"), ("tag-31", "more"), ("kubernetes", "added")]
    assert len(kept) == len(names) + 1


def test_the_shipped_table_folds_githubs_aliases_and_codecourts_own():
    table = tag_table()
    assert canonical(table, "golang") == "go"
    assert canonical(table, "k8s") == "kubernetes"
    assert canonical(table, "ratelimit") == "rate-limiting"
    assert canonical(table, "hacktoberfest") is None
    assert label(table, "cpp") == "C++"


def test_a_dependency_counts_only_when_it_is_a_featured_topic_trying_shorter_prefixes():
    assert dependency_topic(TABLE, "fastapi") == "fastapi"
    assert dependency_topic(TABLE, "spring-boot-starter-web") == "spring-boot"
    assert dependency_topic(TABLE, "react-dom") == "react"
    assert dependency_topic(TABLE, "six") is None
    assert dependency_topic(TABLE, "rate-limiting") is None


def scores(offered) -> list[str]:
    return [entry.tag for entry in offered.topics if entry.group == "repositories"]


def test_a_dependency_adds_half_a_point_and_never_more_than_a_tag_from_the_same_repository():
    snapshot = (
        repository("Python", "django", uses=("django", "fastapi", "six"), days_ago=5),
        repository("Go", uses=("gin",), days_ago=30),
    )
    offered = offer(snapshot)
    assert scores(offered) == ["django", "python", "go", "fastapi", "gin"]


def test_two_recent_repositories_depending_on_a_library_outrank_one_older_tagged_repository():
    snapshot = (
        repository(None, "llm", days_ago=40),
        repository(None, uses=("fastapi",), days_ago=5),
        repository(None, uses=("fastapi",), days_ago=6),
    )
    assert scores(offer(snapshot)) == ["fastapi", "llm"]


def test_a_dependency_of_a_repository_outside_the_window_counts_for_nothing():
    snapshot = (repository("Go", uses=("gin",), days_ago=800),)
    assert scores(offer(snapshot)) == []


def test_a_topic_weighs_from_half_at_the_floor_to_full_at_a_hundred_thousand_repositories():
    assert weight(1_000) == 0.5
    assert weight(1_554) == pytest.approx(0.55, abs=0.005)
    assert weight(4_507) == pytest.approx(0.66, abs=0.005)
    assert weight(22_658) == pytest.approx(0.84, abs=0.005)
    assert weight(100_000) == 1.0
    assert weight(998_532) == 1.0


def test_a_repository_counts_in_full_today_and_three_quarters_at_the_edge_of_the_window():
    assert recency(NOW, NOW) == 1.0
    assert recency(NOW - timedelta(days=365), NOW) == pytest.approx(0.875)
    assert recency(NOW - timedelta(days=730), NOW) == pytest.approx(0.75)
    assert recency(NOW + timedelta(days=3), NOW) == 1.0


def test_each_tag_of_a_repository_pushed_today_adds_its_weight():
    points = tag_points(TABLE, (repository(None, "python", "rate-limiting", "llm-gateway", days_ago=0),), NOW)
    scores = weighted(points, {"python": 998_532, "rate-limiting": 4_507, "llm-gateway": 1_554})
    assert scores == pytest.approx({"python": 1.0, "rate-limiting": 0.66, "llm-gateway": 0.55}, abs=0.005)


def test_a_dependency_adds_half_its_topics_weight():
    points = tag_points(TABLE, (repository(None, uses=("django",), days_ago=0),), NOW)
    assert weighted(points, {"django": 22_658}) == pytest.approx({"django": 0.42}, abs=0.005)


def test_a_year_old_push_gives_its_tags_seven_eighths():
    points = tag_points(TABLE, (repository("Python", days_ago=365),), NOW)
    assert weighted(points, {"python": 998_532}) == pytest.approx({"python": 0.875})


def test_a_repository_tag_counted_below_the_floor_is_never_suggested():
    offered = offer((repository(None, "python", "open-source-contributions"),), {"python": 998_532, "open-source-contributions": 57})
    assert "open-source-contributions" not in tags(offered.topics)


def test_with_equal_points_a_mainstream_tag_outranks_an_uncounted_one_and_a_tag_below_the_floor_leaves():
    snapshot = (repository(None, "fresh-tool", "python", "open-source-contributions"),)
    offered = offer(snapshot, {"python": 998_532, "open-source-contributions": 57})
    assert group(offered, "repositories") == ["python", "fresh-tool"]
    assert offered.preselected == ("python", "fresh-tool")


def test_an_uncounted_tag_with_more_weighted_points_takes_a_main_place_from_a_counted_one():
    names = [f"tag-{index:02}" for index in range(CANDIDATE_CAP + 1)]
    snapshot = (repository(None, *names), repository(None, "uncounted"), repository(None, "uncounted"), repository(None, "uncounted"))
    offered = offer(snapshot, {name: 1_000_000 for name in names})
    assert group(offered, "repositories") == ["uncounted", *names[: CANDIDATE_CAP - 1]]
    assert group(offered, "more") == names[CANDIDATE_CAP - 1 :]


def test_with_nothing_counted_the_list_runs_in_points_order_and_the_strongest_start_selected():
    offered = offer((repository("Python", "llm"), repository("Python", days_ago=300)), {})
    assert group(offered, "repositories") == ["python", "llm"]
    assert group(offered, "more") == []
    assert group(offered, "codecourt") == ["asyncio", "concurrency", "requests", "tls"]
    assert offered.preselected == ("python", "llm")
    assert offered.source == "github"


def test_with_nothing_counted_the_strongest_fill_the_main_list_and_the_rest_wait_under_more():
    names = [f"tag-{index:02}" for index in range(CANDIDATE_CAP + 10)]
    offered = offer((repository(None, *names),), {})
    assert group(offered, "repositories") == names[:CANDIDATE_CAP]
    assert group(offered, "more") == names[CANDIDATE_CAP:]
    assert group(offered, "codecourt") == []
    assert offered.preselected == tuple(names[:PRESELECTED])


def test_a_journey_tag_below_the_floor_is_still_offered_on_codecourt():
    offered = offer((repository(None, "tls"),), {"tls": 400})
    assert "tls" in group(offered, "codecourt")


def test_counting_takes_the_highest_points_first_before_any_popularity():
    snapshot = (repository("Python", "llm"), repository("Python", days_ago=300), repository(None, uses=("django",)))
    assert counting_order(tag_points(TABLE, snapshot, NOW)) == ["python", "llm", "django"]
