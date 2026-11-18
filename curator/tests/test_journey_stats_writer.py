"""The stats file's journey lists follow the tree's journeys: rewriting them for LiCode's own fixtures changes
nothing, and a case added to a track gains a member row and the next position."""

import shutil

import yaml

from curator.services.write import journey_stats
from tests.acceptance.fixture_tree import scratch_tree
from tests.golden.blobs import REPOSITORY_ROOT

STATS = REPOSITORY_ROOT / "docs" / "journey-stats.sql"


def test_the_lists_for_licode_s_own_fixtures_are_the_ones_on_main(tmp_path):
    tree = scratch_tree(tmp_path, ())
    stats = tmp_path / "journey-stats.sql"
    shutil.copy(STATS, stats)
    journey_stats(tree, stats)
    assert stats.read_text() == STATS.read_text()


def test_a_case_added_to_a_track_gains_a_member_row_and_the_next_position(tmp_path):
    tree = scratch_tree(tmp_path, ())
    path = tree / "journeys" / "requests-credentials.yaml"
    document = yaml.safe_load(path.read_text())
    document["cases"].append("requests-4718-strip-header")
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    stats = tmp_path / "journey-stats.sql"
    shutil.copy(STATS, stats)
    journey_stats(tree, stats)
    text = stats.read_text()
    position = len(document["cases"])
    assert "('requests-credentials', 'requests-4718-strip-header')," in text
    assert f"('requests-credentials', {position}, 'requests-4718-strip-header')," in text
    journey_stats(tree, stats)
    assert stats.read_text() == text
