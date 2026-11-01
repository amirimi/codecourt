"""The topic vocabulary and the candidates LiCode offers from a GitHub snapshot: matched topics, then topics close to
them, and a seeded random batch only when nothing matches."""

from pathlib import Path

import pytest
import yaml

from app.topics import (
    CANDIDATE_CAP,
    PRESELECTED,
    RepositorySignals,
    TopicError,
    candidates,
    keep_chosen,
    load_vocabulary,
    repository_signals,
    vocabulary,
)


def repository(language: str | None, *topics: str) -> RepositorySignals:
    return RepositorySignals(language=language, topics=frozenset(topics))


def write_vocabulary(tmp_path: Path, entries: list[dict]) -> Path:
    path = tmp_path / "topics.yaml"
    path.write_text(yaml.safe_dump({"topics": entries}, sort_keys=False))
    return path


def plain_topics(count: int) -> list[dict]:
    return [
        {"key": f"topic-{index}", "label": f"Topic {index}", "signals": {"languages": [], "topics": []}, "related": []}
        for index in range(count)
    ]


def keys(offered) -> list[str]:
    return [entry.topic.key for entry in offered]


def test_the_shipped_vocabulary_loads_and_holds_enough_topics_for_a_random_batch():
    loaded = vocabulary()
    assert len(loaded.topics) >= CANDIDATE_CAP
    assert loaded.has("python")
    assert loaded.has("django")


def test_closeness_runs_both_ways():
    loaded = vocabulary()
    assert "python" not in loaded.topic("django").related
    assert "python" in loaded.neighbours("django")
    assert "django" in loaded.neighbours("python")


def test_a_related_entry_naming_a_missing_topic_is_refused(tmp_path):
    entries = plain_topics(CANDIDATE_CAP)
    entries[0]["related"] = ["nowhere"]
    with pytest.raises(TopicError, match="topic-0 is close to nowhere"):
        load_vocabulary(write_vocabulary(tmp_path, entries))


def test_a_topic_close_to_itself_is_refused(tmp_path):
    entries = plain_topics(CANDIDATE_CAP)
    entries[3]["related"] = ["topic-3"]
    with pytest.raises(TopicError, match="topic-3 lists itself"):
        load_vocabulary(write_vocabulary(tmp_path, entries))


def test_a_vocabulary_smaller_than_the_random_batch_is_refused(tmp_path):
    with pytest.raises(TopicError, match=f"at least {CANDIDATE_CAP}"):
        load_vocabulary(write_vocabulary(tmp_path, plain_topics(CANDIDATE_CAP - 1)))


def test_a_repeated_topic_key_is_refused(tmp_path):
    entries = plain_topics(CANDIDATE_CAP)
    entries[5]["key"] = "topic-4"
    with pytest.raises(TopicError, match="topic-4 is listed twice"):
        load_vocabulary(write_vocabulary(tmp_path, entries))


def test_a_key_that_is_not_kebab_case_is_refused(tmp_path):
    entries = plain_topics(CANDIDATE_CAP)
    entries[2]["key"] = "Topic Two"
    with pytest.raises(TopicError, match="'Topic Two' is not a kebab-case key"):
        load_vocabulary(write_vocabulary(tmp_path, entries))


def test_snapshot_rows_become_signals_and_ignore_malformed_fields():
    rows = [
        {"name": "service", "language": "Python", "topics": ["asyncio", "http"]},
        {"name": "notes", "language": None, "topics": "not-a-list"},
    ]
    assert repository_signals(rows) == (
        repository("Python", "asyncio", "http"),
        repository(None),
    )


def test_an_account_with_only_python_repositories_sees_django_and_no_rust_topic():
    offered = candidates(vocabulary(), (repository("Python"), repository("Python")), "seed")
    shown = keys(offered.topics)
    assert offered.source == "github"
    assert shown[0] == "python"
    assert "django" in shown
    assert not {"rust", "tokio"} & set(shown)


def test_matched_topics_come_first_by_score_then_close_topics_by_their_neighbours_scores():
    snapshot = (
        repository("Python", "asyncio", "http"),
        repository("Go", "cli"),
        repository("Python"),
    )
    offered = candidates(vocabulary(), snapshot, "seed")
    groups = [(entry.topic.key, entry.group) for entry in offered.topics]
    assert groups[:4] == [
        ("python", "matched"),
        ("go", "matched"),
        ("async-cancellation", "matched"),
        ("http-clients", "matched"),
    ]
    assert groups[4] == ("fastapi", "close")
    assert all(group == "close" for _, group in groups[4:])
    assert "rust" not in keys(offered.topics)


def test_the_strongest_matches_start_selected_and_close_topics_do_not():
    snapshot = (
        repository("Python", "asyncio", "http", "docker", "postgresql", "pytest"),
        repository("Python", "asyncio", "docker"),
        repository("Go"),
    )
    offered = candidates(vocabulary(), snapshot, "seed")
    matched = [entry.topic.key for entry in offered.topics if entry.group == "matched"]
    assert len(matched) > PRESELECTED
    assert offered.preselected == tuple(matched[:PRESELECTED])


def test_relevant_topics_are_never_padded_with_random_ones():
    offered = candidates(vocabulary(), (repository(None, "laravel"),), "seed")
    assert keys(offered.topics) == ["laravel", "php", "databases"]


def test_without_a_match_the_account_gets_a_stable_random_batch_with_nothing_selected():
    first = candidates(vocabulary(), (repository("Shell", "dotfiles"),), "account-1")
    again = candidates(vocabulary(), None, "account-1")
    other = candidates(vocabulary(), None, "account-2")
    assert first.source == "random"
    assert len(first.topics) == CANDIDATE_CAP
    assert first.preselected == ()
    assert {entry.group for entry in first.topics} == {"other"}
    assert keys(first.topics) == keys(again.topics)
    assert keys(first.topics) != keys(other.topics)


def test_the_list_never_holds_more_than_the_cap():
    every_signal = tuple(
        repository(None, *topic.repository_topics) for topic in vocabulary().topics if topic.repository_topics
    )
    offered = candidates(vocabulary(), every_signal, "seed")
    assert len(offered.topics) == CANDIDATE_CAP


def test_chosen_topics_stay_in_the_list_and_candidates_fill_the_rest_up_to_the_cap():
    offered = candidates(vocabulary(), None, "account-1")
    outside = next(topic.key for topic in vocabulary().topics if topic.key not in keys(offered.topics))
    kept = keep_chosen(vocabulary(), offered, frozenset({outside, keys(offered.topics)[3]}))
    assert len(kept) == CANDIDATE_CAP
    assert outside in keys(kept)
    assert keys(offered.topics)[3] in keys(kept)
    assert keys(kept)[-1] == outside


def test_chosen_topics_keep_their_group_when_the_candidates_hold_them():
    offered = candidates(vocabulary(), (repository("Python"),), "seed")
    kept = keep_chosen(vocabulary(), offered, frozenset({"django", "php"}))
    groups = {entry.topic.key: entry.group for entry in kept}
    assert groups["django"] == "close"
    assert groups["php"] == "other"
    assert keys(kept)[-1] == "php"
