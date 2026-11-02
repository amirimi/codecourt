"""Topics from repository tags: normalising tags through aliases and stop words, the two-year window, ranking by how
many repositories carry a tag, and filling the list with the tags tracks use."""

from datetime import datetime, timedelta, timezone

from app.topics import (
    CANDIDATE_CAP,
    PRESELECTED,
    RepositorySignals,
    TagTable,
    canonical,
    candidates,
    dependency_topic,
    is_canonical,
    keep_chosen,
    label,
    language_tag,
    repository_signals,
    tag_table,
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
TRACKS = (("python", "asyncio", "concurrency"), ("python", "requests", "tls"))


def repository(language: str | None, *tags: str, days_ago: int = 10, uses: tuple[str, ...] = ()) -> RepositorySignals:
    return RepositorySignals(
        language=language, topics=frozenset(tags), pushed_at=NOW - timedelta(days=days_ago), dependencies=frozenset(uses)
    )


def tags(offered) -> list[str]:
    return [entry.tag for entry in offered]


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


def test_tags_rank_by_how_many_repositories_carry_them_then_by_the_latest_push():
    snapshot = (
        repository("Python", "llm", days_ago=5),
        repository("Go", "golang", "rate-limiter", days_ago=20),
        repository("Python", "llm", "ml", days_ago=40),
    )
    offered = candidates(TABLE, snapshot, TRACKS, NOW)
    mine = [entry.tag for entry in offered.topics if entry.group == "repositories"]
    assert mine == ["llm", "python", "go", "rate-limiting", "machine-learning"]
    assert offered.source == "github"


def test_one_repository_carrying_a_tag_twice_counts_once():
    offered = candidates(TABLE, (repository("Python", "python", "python3"), repository("Go", days_ago=30)), TRACKS, NOW)
    assert tags(offered.topics)[:2] == ["python", "go"]


def test_a_repository_pushed_more_than_two_years_ago_or_never_counts_for_nothing():
    snapshot = (
        repository("Go", "grpc", days_ago=731),
        repository("Python", days_ago=729),
        RepositorySignals(language="Rust", topics=frozenset(), pushed_at=None),
    )
    mine = [entry.tag for entry in candidates(TABLE, snapshot, TRACKS, NOW).topics if entry.group == "repositories"]
    assert mine == ["python"]


def test_the_strongest_five_start_selected():
    snapshot = tuple(repository(None, *[f"tag-{index}" for index in range(count)]) for count in range(1, 9))
    offered = candidates(TABLE, snapshot, TRACKS, NOW)
    assert len(offered.preselected) == PRESELECTED
    assert offered.preselected == tuple(tags(offered.topics)[:PRESELECTED])


def test_tags_that_tracks_use_fill_the_list_and_never_repeat_a_repository_tag():
    offered = candidates(TABLE, (repository("Python", "llm"),), TRACKS, NOW)
    assert [(entry.tag, entry.group) for entry in offered.topics] == [
        ("llm", "repositories"),
        ("python", "repositories"),
        ("asyncio", "licode"),
        ("concurrency", "licode"),
        ("requests", "licode"),
        ("tls", "licode"),
    ]


def test_without_a_snapshot_only_the_tags_tracks_use_are_offered_and_none_start_selected():
    offered = candidates(TABLE, None, TRACKS, NOW)
    assert tags(offered.topics) == ["python", "asyncio", "concurrency", "requests", "tls"]
    assert {entry.group for entry in offered.topics} == {"licode"}
    assert offered.preselected == ()
    assert offered.source == "licode"


def test_the_list_never_holds_more_than_the_cap():
    snapshot = (repository(None, *[f"tag-{index}" for index in range(CANDIDATE_CAP + 10)]),)
    assert len(candidates(TABLE, snapshot, TRACKS, NOW).topics) == CANDIDATE_CAP


def test_saved_tags_stay_in_the_list_and_those_no_longer_offered_come_last():
    offered = candidates(TABLE, (repository("Python", "llm"),), TRACKS, NOW)
    kept = keep_chosen(TABLE, offered, frozenset({"llm", "kubernetes"}))
    assert [(entry.tag, entry.group) for entry in kept][-1] == ("kubernetes", "saved")
    assert ("llm", "repositories") in [(entry.tag, entry.group) for entry in kept]


def test_saved_tags_take_their_places_before_candidates_fill_the_rest():
    snapshot = (repository(None, *[f"tag-{index}" for index in range(CANDIDATE_CAP)]),)
    chosen = frozenset({"kubernetes", "terraform"})
    kept = keep_chosen(TABLE, candidates(TABLE, snapshot, TRACKS, NOW), chosen)
    assert len(kept) == CANDIDATE_CAP
    assert chosen <= set(tags(kept))


def test_the_shipped_table_folds_githubs_aliases_and_licodes_own():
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
    offered = candidates(TABLE, snapshot, TRACKS, NOW)
    assert scores(offered) == ["django", "python", "go", "fastapi", "gin"]


def test_two_repositories_depending_on_a_library_match_one_tagged_repository():
    snapshot = (
        repository(None, "llm", days_ago=40),
        repository(None, uses=("fastapi",), days_ago=5),
        repository(None, uses=("fastapi",), days_ago=6),
    )
    assert scores(candidates(TABLE, snapshot, TRACKS, NOW)) == ["fastapi", "llm"]


def test_a_dependency_of_a_repository_outside_the_window_counts_for_nothing():
    snapshot = (repository("Go", uses=("gin",), days_ago=800),)
    assert scores(candidates(TABLE, snapshot, TRACKS, NOW)) == []
