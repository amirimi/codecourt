"""The evidence harness against the two hand-written redirect cases, and the harness rules of docs/curator.md section 15.

The hand-written excerpts leave out `from .compat import urlparse`, which upstream holds, so each test run maps a
copy of the excerpt with that one import line restored, and `requests/compat.py` to the line upstream ends at. The
default-ports case shows `should_strip_auth` without `rebuild_auth`, so its cells are read from `should_strip_auth`,
whose True is the strip `rebuild_auth` performs."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from app import evidence_harness
from app.practice import FIXTURES


HARNESS = Path(evidence_harness.__file__)
CASES = FIXTURES / "cases"
ROOT_URI = CASES / "redirect-auth-root-uri"
DEFAULT_PORTS = CASES / "redirect-auth-default-ports"
ALLOW = ["urllib.parse", "re", "collections", "functools", "itertools", "posixpath", "ipaddress", "base64", "codecs", "string"]
URLPARSE_IMPORT = "from .compat import urlparse\n"
COMPAT = "from urllib.parse import urlparse\n"
REBUILD_AUTH = "requests/sessions.py::SessionRedirectMixin.rebuild_auth"
SHOULD_STRIP_AUTH = "requests/sessions.py::SessionRedirectMixin.should_strip_auth"
REVISIONS = ("dd754d13", "3fbdd888", "857e9b7a", "7c812e91", "ea9436a5")
TABLE = {
    ("https://example.com/a", "https://other.org/b"): "strip strip strip strip strip",
    ("https://example.com/a", "http://example.com/b"): "keep strip strip strip strip",
    ("http://example.com/a", "https://example.com/b"): "keep strip keep keep keep",
    ("http://example.com:80/a", "https://example.com:443/b"): "keep strip keep keep keep",
    ("https://example.com:443/a", "https://example.com/b"): "keep strip strip strip keep",
    ("http://example.com/a", "http://example.com:80/b"): "keep strip strip strip keep",
    ("https://example.com:8443/a", "https://example.com/b"): "keep strip strip strip strip",
    ("http://example.com:443/a", "http://example.com/b"): "keep strip strip strip strip",
    ("https://example.com/a", "https://example.com/b"): "keep keep keep keep keep",
}


def expected(revision: str) -> list[str]:
    column = REVISIONS.index(revision)
    return [cells.split()[column] for cells in TABLE.values()]


def rebuild_auth_probe(index: int, old: str, new: str) -> dict:
    return {
        "id": f"row{index}",
        "target": REBUILD_AUTH,
        "args": [{"$ns": {"url": new, "headers": {"Authorization": "Basic secret"}}}, {"$ns": {"request": {"$ns": {"url": old}}}}],
        "self_attrs": {"trust_env": False},
        "read": "'Authorization' in args[0].headers",
    }


def should_strip_auth_probe(index: int, old: str, new: str) -> dict:
    return {"id": f"row{index}", "target": SHOULD_STRIP_AUTH, "args": [old, new], "self_attrs": {}, "read": "return"}


def run_harness(root: Path, probes: list[dict], files: dict[str, str]) -> dict:
    request = root / "probes.json"
    request.write_text(json.dumps({"stdlib_allow": ALLOW, "probes": probes}))
    pairs = [f"{upstream}={local}" for upstream, local in files.items()]
    finished = subprocess.run([sys.executable, "-I", str(HARNESS), str(request), str(root), *pairs], capture_output=True, text=True, timeout=120, check=True)
    return json.loads(finished.stdout)


def excerpt_root(tmp_path: Path, case: Path, side: str) -> dict[str, str]:
    (tmp_path / "sessions.py").write_text(URLPARSE_IMPORT + (case / f"sessions.{side}.py").read_text())
    (tmp_path / "compat.py").write_text(COMPAT)
    files = {"requests/sessions.py": "sessions.py", "requests/compat.py": "compat.py"}
    utils = case / f"utils.{side}.py"
    if utils.is_file():
        (tmp_path / "utils.py").write_text(utils.read_text())
        files["requests/utils.py"] = "utils.py"
    return files


def cells(payload: dict, keep_when: bool) -> list[str]:
    found = []
    for result in payload["results"]:
        assert result["outcome"] == "value", result
        if result["value"] is keep_when:
            found.append("keep")
        else:
            found.append("strip")
    return found


@pytest.mark.parametrize(("side", "revision"), [("before", "dd754d13"), ("after", "857e9b7a")])
def test_rebuild_auth_in_the_root_uri_case_gives_the_reference_cells(tmp_path, side, revision):
    files = excerpt_root(tmp_path, ROOT_URI, side)
    probes = [rebuild_auth_probe(index, old, new) for index, (old, new) in enumerate(TABLE)]
    payload = run_harness(tmp_path, probes, files)
    assert payload["harness_sha256"] == evidence_harness.sha256_file(HARNESS)
    assert cells(payload, True) == expected(revision)


@pytest.mark.parametrize(("side", "revision"), [("before", "857e9b7a"), ("after", "ea9436a5")])
def test_should_strip_auth_in_the_default_ports_case_gives_the_reference_cells(tmp_path, side, revision):
    files = excerpt_root(tmp_path, DEFAULT_PORTS, side)
    probes = [should_strip_auth_probe(index, old, new) for index, (old, new) in enumerate(TABLE)]
    assert cells(run_harness(tmp_path, probes, files), False) == expected(revision)


def test_the_result_names_the_executed_lines_and_the_kept_ranges(tmp_path):
    files = excerpt_root(tmp_path, DEFAULT_PORTS, "after")
    payload = run_harness(tmp_path, [should_strip_auth_probe(0, "https://example.com:443/a", "https://example.com/b")], files)
    result = payload["results"][0]
    assert result["value"] is False and result["exception"] is None
    assert result["lines"] == [9, 10, 11, 17, 22, 23, 24, 25, 26, 27]
    assert result["used"] == {"requests/compat.py": [[1, 1]], "requests/sessions.py": [[1, 1], [2, 2], [5, 5], [7, 30]], "requests/utils.py": [[5, 5]]}


def observe(tmp_path: Path, source: str, target: str, read: str, seconds: float) -> evidence_harness.Result:
    module = tmp_path / "mod.py"
    module.write_text(source)
    request = {"stdlib_allow": ALLOW, "probes": [{"id": "p", "target": f"pkg/mod.py::{target}", "args": [2], "self_attrs": {}, "read": read}]}
    return evidence_harness.observe_all(request, {"pkg/mod.py": module}, seconds)[0]


def test_a_target_that_touches_an_unresolved_name_is_unharnessable(tmp_path):
    result = observe(tmp_path, "def double(x):\n    return helper(x) * 2\n", "double", "return", 5)
    assert result.outcome == "unharnessable"
    assert result.detail == "touched helper"


def test_an_unresolved_name_the_run_never_reaches_changes_nothing(tmp_path):
    source = "def double(x):\n    if x > 100:\n        return helper(x)\n    return x * 2\n"
    assert observe(tmp_path, source, "double", "return", 5).value == 4


FORBIDDEN = {
    "Global": "def target(x):\n    global y\n    return x\n",
    "Nonlocal": "def target(x):\n    y = 1\n    def inner():\n        nonlocal y\n    return x\n",
    "Import": "def target(x):\n    import os\n    return x\n",
    "ImportFrom": "def target(x):\n    from os import path\n    return x\n",
    "name __builtins__": "def target(x):\n    return __builtins__\n",
    "attribute __class__": "def target(x):\n    return x.__class__\n",
    "getattr without a literal name": "def target(x):\n    name = 'real'\n    return getattr(x, name)\n",
    "setattr without a literal name": "def target(x):\n    return setattr(x, '__dict__', 1)\n",
    **{f"call to {name}": f"def target(x):\n    return {name}('x')\n" for name in sorted(evidence_harness.FORBIDDEN_NAMES)},
}


@pytest.mark.parametrize("node", sorted(FORBIDDEN))
def test_each_forbidden_node_is_refused_by_name(tmp_path, node):
    result = observe(tmp_path, FORBIDDEN[node], "target", "return", 5)
    assert result.outcome == "unharnessable"
    assert result.detail is not None and f"refused {node}" in result.detail


def test_getattr_with_a_literal_name_is_allowed(tmp_path):
    assert observe(tmp_path, "def target(x):\n    return getattr(x, 'real')\n", "target", "return", 5).value == 2


def test_a_loop_that_never_ends_is_a_timeout(tmp_path):
    result = observe(tmp_path, "def target(x):\n    while True:\n        pass\n", "target", "return", 1)
    assert result.outcome == "timeout"


def test_an_annotation_that_names_a_missing_class_does_not_fail(tmp_path):
    source = "class Box:\n    size: Missing\n\n    def grow(self, x: Missing) -> Absent:\n        return x + 1\n"
    assert observe(tmp_path, source, "Box.grow", "return", 5).value == 3


def test_a_missing_target_is_absent_and_an_exception_is_raised_by_type_name(tmp_path):
    assert observe(tmp_path, "def other(x):\n    return x\n", "target", "return", 5).outcome == "absent"
    raised = observe(tmp_path, "def target(x):\n    return x / 0\n", "target", "return", 5)
    assert raised.outcome == "raised" and raised.exception == "ZeroDivisionError"
