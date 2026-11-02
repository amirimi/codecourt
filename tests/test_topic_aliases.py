"""Building the alias table from GitHub's explore topics: names, aliases across wrapped lines, and conflicts."""

from pathlib import Path

from app.topic_aliases import alias_table, read_topics


def topic(root: Path, folder: str, front_matter: str) -> None:
    (root / "topics" / folder).mkdir(parents=True)
    (root / "topics" / folder / "index.md").write_text(f"---\n{front_matter}\n---\nBody text.\n")


def test_aliases_on_wrapped_lines_map_to_their_topic_with_its_display_name(tmp_path):
    topic(tmp_path, "go", "aliases: golang, golang-examples\ndisplay_name: Go\ntopic: go")
    topic(
        tmp_path,
        "machine-learning",
        "aliases: machine-learning-algorithms,\n  machinelearning, ml\ndisplay_name: Machine learning\ntopic: machine-learning",
    )
    table = alias_table(read_topics(tmp_path))
    assert table["names"] == {"go": "Go", "machine-learning": "Machine learning"}
    assert table["aliases"] == {
        "golang": "go",
        "golang-examples": "go",
        "machine-learning-algorithms": "machine-learning",
        "machinelearning": "machine-learning",
        "ml": "machine-learning",
    }


def test_a_topic_without_aliases_or_a_display_name_still_counts_under_its_own_name(tmp_path):
    topic(tmp_path, "tls", "topic: tls")
    assert alias_table(read_topics(tmp_path)) == {"names": {"tls": "tls"}, "aliases": {}}


def test_an_alias_two_topics_claim_goes_to_the_first_by_name_and_a_featured_topic_is_never_an_alias(tmp_path):
    topic(tmp_path, "api", "aliases: apis, rest\ndisplay_name: API\ntopic: api")
    topic(tmp_path, "rest-api", "aliases: rest, api\ndisplay_name: REST API\ntopic: rest-api")
    table = alias_table(read_topics(tmp_path))
    assert table["aliases"] == {"apis": "api", "rest": "api"}
