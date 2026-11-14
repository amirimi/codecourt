"""The tier-2 test entry point. Runs the requested test functions of the tree mounted at /work/tree with the project's
environment at /env and writes one JSON document to stdout, nothing else.

/work/request.json holds {"nodes": [...], "overlay": [...], "test_seconds": n, "source_root": ""}. The tree already
has the overlay laid over it. The stand-in metadata of the project is at /work/meta. When pytest cannot start, every
requested test is `errored` with the last error its output names."""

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


def import_path(request):
    paths = [os.path.join(WORK, "meta")]
    if request["source_root"]:
        paths.append(os.path.join(TREE, request["source_root"]))
    else:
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


def last_error(output):
    found = ("SessionError", None)
    for line in output.splitlines():
        matched = FINAL_ERROR.match(line.strip())
        if matched is not None:
            found = (matched.group(1).split(".")[-1], (matched.group(2) or "")[:200] or None)
    return found


def failed_session(request, output):
    exception, detail = last_error(output)
    results = [{"node": node, "outcome": "errored", "exception": exception, "detail": detail, "used": {}} for node in request["nodes"]]
    return {"results": results}


def main():
    with open(REQUEST) as handle:
        request = json.load(handle)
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
    command = [sys.executable, "-m", "pytest", "-p", "curator_trace", "-p", "no:cacheprovider", "-o", "addopts=", "-q", "--rootdir", TREE, *files_of(request["nodes"])]
    try:
        finished = subprocess.run(command, cwd=TREE, env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=BATCH_SECONDS)
        output = finished.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        output = "E   CuratorTimeout: the batch ran past its time limit"
    if os.path.exists(OUT):
        with open(OUT) as handle:
            document = json.load(handle)
    else:
        document = failed_session(request, output)
    sys.stderr.write(output[-4000:])
    sys.stdout.write(json.dumps(document, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
