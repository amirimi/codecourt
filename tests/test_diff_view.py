import yaml

from app.diffview import build_files, cited_line_keys
from app.diffview.model import ExpanderRow, HunkRow
from app.seed import FIXTURE_PATH


GO_PATCH = """@@ -10,3 +10,3 @@ func labels(code bool) Labels {
 func labels(code bool) Labels {
-\treturn emptyLabels
+\treturn labels
 }
"""

PYTHON_PATCH = (
    "\n".join(
        ["@@ -1,13 +1,13 @@ import os", " import os"]
        + [" "] * 11
        + ["-def parse(line):", "+def parse(line, limit=None):"]
    )
    + "\n"
)


def rows_of(diff_file, kind):
    return [row for row in diff_file.rows if row.kind == kind]


def test_line_numbers_follow_both_sides():
    diff_file = build_files([{"path": "labels.go", "diff": GO_PATCH}])[0]
    lines = rows_of(diff_file, "line")

    assert [(line.old_number, line.new_number) for line in lines] == [
        (10, 10),
        (11, None),
        (None, 11),
        (12, 12),
    ]


def test_hunk_header_is_its_own_row():
    diff_file = build_files([{"path": "labels.go", "diff": GO_PATCH}])[0]
    header = rows_of(diff_file, "hunk")[0]

    assert isinstance(header, HunkRow)
    assert header.header == "@@ -10,3 +10,3 @@"
    assert header.section == "func labels(code bool) Labels {"


def test_server_keeps_both_sides_plain_for_prism():
    diff_file = build_files([{"path": "labels.go", "diff": GO_PATCH}])[0]
    changed_lines = [line for line in rows_of(diff_file, "line") if line.line_kind != "context"]

    assert len(changed_lines) == 2
    for line in changed_lines:
        assert {segment.css_class for segment in line.segments} == {""}
        assert "return" in "".join(segment.text for segment in line.segments)


def test_word_level_marks_only_the_changed_span():
    diff_file = build_files([{"path": "labels.go", "diff": GO_PATCH}])[0]
    lines = rows_of(diff_file, "line")

    changed = {
        line.line_kind: "".join(segment.text for segment in line.segments if segment.changed)
        for line in lines
        if line.line_kind != "context"
    }
    assert changed == {"removed": "emptyLabels", "added": "labels"}
    assert all(not segment.changed for segment in lines[0].segments)


def test_long_context_run_collapses_into_one_expandable_band():
    diff_file = build_files([{"path": "parser.py", "diff": PYTHON_PATCH}])[0]
    expander = rows_of(diff_file, "expander")[0]
    hidden = [line for line in rows_of(diff_file, "line") if line.band == expander.band]

    assert isinstance(expander, ExpanderRow)
    assert expander.direction == "up"
    assert expander.hidden == len(hidden) == 9
    assert [line.new_number for line in hidden] == [1, 2, 3, 4, 5, 6, 7, 8, 9]
    assert diff_file.rows.index(expander) < diff_file.rows.index(hidden[0])


def test_visible_context_stays_next_to_the_change():
    diff_file = build_files([{"path": "parser.py", "diff": PYTHON_PATCH}])[0]
    visible = [line for line in rows_of(diff_file, "line") if line.band is None]

    assert [(line.old_number, line.new_number) for line in visible] == [
        (10, 10),
        (11, 11),
        (12, 12),
        (13, None),
        (None, 13),
    ]


def test_one_item_can_span_several_files():
    diff_files = build_files(
        [
            {"path": "labels.go", "diff": GO_PATCH},
            {"path": "parser.py", "diff": PYTHON_PATCH},
        ]
    )

    assert [diff_file.path for diff_file in diff_files] == ["labels.go", "parser.py"]
    assert [diff_file.language for diff_file in diff_files] == ["go", "python"]
    assert (diff_files[0].added, diff_files[0].removed) == (1, 1)


def test_cited_line_keys_cover_both_gutters():
    keys = cited_line_keys(build_files([{"path": "labels.go", "diff": GO_PATCH}]))

    assert ("labels.go", "old", 11) in keys
    assert ("labels.go", "new", 11) in keys
    assert ("labels.go", "new", 99) not in keys


def test_every_seeded_file_renders():
    items = yaml.safe_load(FIXTURE_PATH.read_text())["items"]

    for item in items:
        diff_files = build_files(item["files"])
        assert diff_files
        for diff_file in diff_files:
            assert rows_of(diff_file, "hunk")
            assert rows_of(diff_file, "line")
            assert {row.kind for row in diff_file.rows} <= {"hunk", "expander", "line"}
