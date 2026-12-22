"""The stats file's journey lists follow the tree's journeys: rewriting them for CodeCourt's own fixtures changes
nothing, and a case added to a track gains a member row and the next position."""

import shutil

import yaml

from curator.services.write import journey_stats
from tests.acceptance.fixture_tree import scratch_tree


def test_the_lists_for_codecourt_s_own_fixtures_are_the_ones_on_main(tmp_path, codecourt_main):
    tree = scratch_tree(codecourt_main, tmp_path, ())
    stats = tmp_path / "journey-stats.sql"
    shutil.copy(codecourt_main.root / codecourt_main.contract.journey_stats, stats)
    journey_stats(tree, stats)
    assert stats.read_text() == (codecourt_main.root / codecourt_main.contract.journey_stats).read_text()


def test_a_case_added_to_a_track_gains_a_member_row_and_the_next_position(tmp_path, codecourt):
    tree = scratch_tree(codecourt, tmp_path, ())
    path = tree / "journeys" / "requests-credentials.yaml"
    document = yaml.safe_load(path.read_text())
    document["cases"].append("requests-4718-strip-header")
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    stats = tmp_path / "journey-stats.sql"
    shutil.copy(codecourt.root / codecourt.contract.journey_stats, stats)
    journey_stats(tree, stats)
    text = stats.read_text()
    position = len(document["cases"])
    assert "('requests-credentials', 'requests-4718-strip-header')," in text
    assert f"('requests-credentials', {position}, 'requests-4718-strip-header')," in text
    journey_stats(tree, stats)
    assert stats.read_text() == text
