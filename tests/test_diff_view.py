from app.patches import cited_line_keys, git_patch, parse_patch, patch_summary
from app.practice import journeys


GO_PATCH = """@@ -10,3 +10,3 @@ func labels(code bool) Labels {
 func labels(code bool) Labels {
-\treturn emptyLabels
+\treturn labels
 }
"""

PYTHON_PATCH = """@@ -1,2 +1,2 @@
 import os
-def parse(line):
+def parse(line, limit=None):
"""


def test_fixture_body_becomes_a_standard_git_patch():
    patch = git_patch([{"path": "labels.go", "diff": GO_PATCH}])

    assert patch.startswith("diff --git a/labels.go b/labels.go\n")
    assert "--- a/labels.go\n+++ b/labels.go\n@@ -10,3 +10,3 @@" in patch


def test_patch_parser_preserves_both_line_number_sides():
    parsed = parse_patch([{"path": "labels.go", "diff": GO_PATCH}])
    lines = list(parsed[0][0])

    assert [(line.source_line_no, line.target_line_no) for line in lines] == [
        (10, 10),
        (11, None),
        (None, 11),
        (12, 12),
    ]


def test_summary_and_multi_file_headers_are_derived_from_the_patch():
    files = [
        {"path": "labels.go", "diff": GO_PATCH},
        {"path": "parser.py", "diff": PYTHON_PATCH},
    ]
    summary = patch_summary(files)
    parsed = parse_patch(files)

    assert [changed_file.path for changed_file in parsed] == ["labels.go", "parser.py"]
    assert summary["file_count"] == 2
    assert summary["additions"] == 2
    assert summary["deletions"] == 2


def test_cited_line_keys_cover_context_and_changed_gutters():
    keys = cited_line_keys([{"path": "labels.go", "diff": GO_PATCH}])

    assert ("labels.go", "old", 10) in keys
    assert ("labels.go", "new", 10) in keys
    assert ("labels.go", "old", 11) in keys
    assert ("labels.go", "new", 11) in keys
    assert ("labels.go", "new", 99) not in keys


def test_every_case_file_is_a_valid_patch():
    for case in (case for journey in journeys() for case in journey.cases):
        parsed = parse_patch(case.files)
        assert parsed
        assert len(parsed) == len(case.files)
        for changed_file in parsed:
            assert list(changed_file)
            assert changed_file.added + changed_file.removed > 0
