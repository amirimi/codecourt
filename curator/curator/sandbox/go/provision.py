"""The Go tier's provisioning entry point. Downloads the modules of the directories named in /work/request.json,
{"directories": [...]}, into the module cache mounted at /modules, with network, and writes one JSON document to
stdout: {"status": "resolved" or "unresolved", "detail": ...}. It compiles and runs no downloaded code. The module files
at /work/tree are copied first, because `go` updates them in place."""

import json
import os
import shutil
import subprocess
import sys
import tempfile

SECONDS = 840


def variables(home):
    found = dict(os.environ)
    found.update({"HOME": home, "GOCACHE": f"{home}/cache", "GOMODCACHE": "/modules", "GOFLAGS": "-mod=mod -modcacherw", "GOWORK": "off", "GOTOOLCHAIN": "local"})
    return found


def failure(output):
    lines = [line.strip() for line in output.decode("utf-8", "replace").splitlines() if line.strip()]
    if not lines:
        return "go mod download gave no output"
    return lines[-1][:200]


def download(tree, directory, home):
    """Why one module's dependencies could not be downloaded, or None."""
    try:
        finished = subprocess.run(["go", "mod", "download"], cwd=os.path.join(tree, directory), env=variables(home), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=SECONDS)
    except subprocess.TimeoutExpired:
        return "go mod download ran past its time limit"
    if finished.returncode != 0:
        return failure(finished.stdout)
    return None


def main():
    with open("/work/request.json") as handle:
        request = json.load(handle)
    document = {"status": "resolved", "detail": ""}
    with tempfile.TemporaryDirectory() as home:
        tree = os.path.join(home, "tree")
        shutil.copytree("/work/tree", tree)
        for directory in request["directories"]:
            problem = download(tree, directory, home)
            if problem is not None:
                document = {"status": "unresolved", "detail": problem}
                break
    sys.stdout.write(json.dumps(document, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
