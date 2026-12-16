"""The tier-2 test entry point. Runs the requested test functions of the tree mounted at /work/tree with the project's
environment at /env and writes one JSON document to stdout, nothing else.

/work/request.json holds {"nodes": [...], "overlay": [...], "test_seconds": n, "source_root": "", "plugins": [...]}.
The tree already has the overlay laid over it. A `src` layout imports its packages from `src/` first and its top-level test helpers
from the tree after it. The stand-in metadata of the project is at /work/meta. When pytest cannot start, every
requested test is `errored` with the last error its output names, or with its last line when it names none.

A mark the change's test file uses and the revision's configuration does not register is pytest's own warning, which a
project's `filterwarnings = error` would turn into a failure, so it is ignored from pytest 4.5, which names it.

A pytest plugin that a dependency registers, and that cannot import in this environment, stops pytest before any test
runs. When the first session gives no results, a second one runs with plugin autoloading off, so such a plugin costs
only the tests that need its fixtures. The plugins that the project's own `addopts` loads or turns off join the first
session alone."""

import importlib.metadata
import json
import os
import re
import subprocess
import sys

WORK = "/work"
TREE = "/work/tree"
REQUEST = "/work/request.json"
OUT = "/tmp/curator-results.json"
PLUGIN_DIRECTORY = os.path.dirname(os.path.abspath(__file__))
FINAL_ERROR = re.compile(r"^E\s+([A-Za-z_][\w.]*)(?::\s*(.*))?$")
BATCH_SECONDS = 290
UNKNOWN_MARK = ("-W", "ignore::pytest.PytestUnknownMarkWarning")
UNKNOWN_MARK_SINCE = (4, 5)
VERSION_PREFIX = re.compile(r"^(\d+)\.(\d+)")


def noise(version):
    """The warnings pytest itself raises that the run ignores, for the pytest version installed. The unknown-mark
    category exists from pytest 4.5, and an older pytest refuses a filter that names it."""
    found = VERSION_PREFIX.match(version)
    if found is None or (int(found.group(1)), int(found.group(2))) < UNKNOWN_MARK_SINCE:
        return ()
    return UNKNOWN_MARK


def pytest_version():
    return importlib.metadata.version("pytest")


def import_path(request):
    paths = [os.path.join(WORK, "meta")]
    if request["source_root"]:
        paths.append(os.path.join(TREE, request["source_root"]))
    paths.append(TREE)
    paths.append(PLUGIN_DIRECTORY)
    return os.pathsep.join(paths)


def files_of(nodes):
    found = []
    for node in nodes:
        path = node.split("::", 1)[0]
        if path not in found:
            found.append(path)
    return found


def last_line(output):
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines:
        return None
    return lines[-1][:200]


def last_error(output):
    found = ("SessionError", last_line(output))
    for line in output.splitlines():
        matched = FINAL_ERROR.match(line.strip())
        if matched is not None:
            found = (matched.group(1).split(".")[-1], (matched.group(2) or "")[:200] or None)
    return found


def failed_session(request, output):
    exception, detail = last_error(output)
    results = [{"node": node, "outcome": "errored", "exception": exception, "detail": detail, "used": {}} for node in request["nodes"]]
    return {"results": results}


def pytest_command(nodes, version, plugins):
    """The pytest session over the files that hold the nodes. A file that cannot be collected marks only its own nodes,
    and the other files still run."""
    chosen = [part for plugin in plugins for part in ("-p", plugin)]
    return [sys.executable, "-m", "pytest", "-p", "curator_trace", "-p", "no:cacheprovider", *chosen, "-o", "addopts=", *noise(version), "-q", "--continue-on-collection-errors", "--rootdir", TREE, *files_of(nodes)]


def session(request, autoload, plugins):
    environment = dict(os.environ)
    environment.update(
        {
            "PYTHONPATH": import_path(request),
            "PYTHONDONTWRITEBYTECODE": "1",
            "HOME": "/tmp",
            "CURATOR_TRACE_REQUEST": REQUEST,
            "CURATOR_TRACE_ROOT": TREE,
            "CURATOR_TRACE_OUT": OUT,
        }
    )
    if not autoload:
        environment["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    try:
        finished = subprocess.run(pytest_command(request["nodes"], pytest_version(), plugins), cwd=TREE, env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=BATCH_SECONDS // 2)
        output = finished.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        output = "E   CuratorTimeout: the batch ran past its time limit"
    if not os.path.exists(OUT):
        return None, output
    with open(OUT) as handle:
        return json.load(handle), output


def main():
    with open(REQUEST) as handle:
        request = json.load(handle)
    document, output = session(request, True, request["plugins"])
    if document is None:
        document, output = session(request, False, [])
    if document is None:
        document = failed_session(request, output)
    sys.stderr.write(output[-4000:])
    sys.stdout.write(json.dumps(document, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
