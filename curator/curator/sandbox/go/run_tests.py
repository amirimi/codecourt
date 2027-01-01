"""The Go tier's test entry point, in two containers over one /build volume. `compile` lays the tree mounted at /work/tree
in the volume and compiles each package's tests against the module cache mounted at /modules. `run` runs the requested
tests and writes one JSON document to stdout, nothing else.

Compiling runs none of the repository's code, so its cache at /cache is kept between batches. `run` has no such mount, so
no test can change what a later batch compiles.

/work/request.json holds {"nodes": [...], "names": {directory: module path}, "directories": {node: module directory},
"repeats": n, "test_seconds": n, "batch_seconds": n, "compile_seconds": n, "cache_bytes": n}. The tree already has the
overlay laid over it. It is copied to the batch's own /build volume, because `go` updates module files in place and tests write beside their sources.

Each package's test binary is compiled once, with coverage of every module of the repository, and runs each test alone,
`repeats` times, so a test's covered lines are its own. Go compiles every test file of a package together. When that
fails, the compiler names the file of each error. A test whose own file fails reads `errored` with `build`, unless the
error is a dependency the environment lacks or a test declared twice. Every other test of the package reads
`harness_error`, because nothing ran it.

A method test runs as a subtest of the function in its package that hands its type to a runner, as grpc-go's
`RunSubTests` and testify's `suite.Run` do. The first drops `Test` from the subtest's name and the second keeps it."""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

TREE = "/work/tree"
REQUEST = "/work/request.json"
BUILD = "/build"
CACHE = "/cache"
COMPILED = f"{BUILD}/compiled.json"
ERROR_LINE = re.compile(r"^(\S+\.go):\d+(?::\d+)?: (.+)$", re.MULTILINE)
MISSING_PACKAGE = re.compile(r"(?:providing package|provides package|^package) (\S+?)(?:[:;,]|\s|$)")
REDECLARED = "redeclared in this block"
PACKAGE_CLAUSE = re.compile(r"^package\s+(\w+)", re.MULTILINE)
TEST_FUNCTION = re.compile(r"^func (Test\w*)\(\w+ \*testing\.T\) \{(.*?)^\}", re.MULTILINE | re.DOTALL)
TEST_LOG = re.compile(r"^\s+\w+_test\.go:\d+: ?(.*)$")
ASSERTION = re.compile(r"^\s+Error:\s+(.*)$")
TIMED_OUT = re.compile(r"^panic: (test timed out after .*)$", re.MULTILINE)
PANIC = re.compile(r"^(panic|fatal error): (.*?)(?: \[recovered.*\])?$", re.MULTILINE)
PROFILE_LINE = re.compile(r"^(.+):(\d+)\.\d+,(\d+)\.\d+ \d+ (\d+)$")
GRACE_SECONDS = 15


def read(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def package_of(source):
    found = PACKAGE_CLAUSE.search(source)
    if found is None:
        return None
    return found.group(1)


def entry_function(directory, file_name, receiver):
    """The test function of the file's own package that names a value of the receiver's type."""
    package = package_of(read(os.path.join(directory, file_name)))
    value = re.compile(r"\b(?:" + re.escape(receiver) + r"\{|new\(" + re.escape(receiver) + r"\))")
    for name in sorted(os.listdir(directory)):
        if not name.endswith("_test.go"):
            continue
        source = read(os.path.join(directory, name))
        if package_of(source) != package:
            continue
        for function in TEST_FUNCTION.finditer(source):
            if value.search(function.group(2)):
                return function.group(1)
    return None


def selector(directory, file_name, test):
    """The `-test.run` pattern of one test and the pattern of the name its output goes by."""
    if "." not in test:
        return f"^{test}$", test
    receiver, method = test.split(".", 1)
    entry = entry_function(directory, file_name, receiver)
    if entry is None:
        return None
    bare = f"(Test)?{method[len('Test'):]}"
    return f"^{entry}$/^{bare}$", f"{entry}/{bare}"


def build_errors(output, module):
    """The compiler's messages by the file each names, as a path in the tree."""
    found = {}
    for path, message in ERROR_LINE.findall(output):
        found.setdefault(os.path.normpath(os.path.join(module, path)), []).append(message)
    return found


def own_package(name, names):
    return any(name == module or name.startswith(f"{module}/") for module in names.values())


def own_error(message, names):
    if REDECLARED in message:
        return False
    missing = MISSING_PACKAGE.search(message)
    return missing is None or own_package(missing.group(1), names)


def last_line(output):
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines:
        return "the build gave no output"
    return lines[-1]


def build_failure(node, broken, output, names):
    own = [message for message in broken.get(node.split("::", 1)[0], []) if own_error(message, names)]
    if own:
        return "errored", "build", own[0][:200]
    first = next((f"{path}: {messages[0]}" for path, messages in broken.items()), last_line(output))
    return "harness_error", None, f"the package's tests do not build: {first}"[:200]


def last_message(output):
    """The last message the test logged from a test file, which for a testify assertion is its `Error` line."""
    found = None
    pending = False
    for line in output.splitlines():
        logged = TEST_LOG.match(line)
        assertion = ASSERTION.match(line)
        if logged is not None:
            pending = not logged.group(1).strip()
            if not pending:
                found = logged.group(1).strip()
        elif pending and assertion is not None:
            found = assertion.group(1).strip()
            pending = False
    if found is None:
        return None
    return found[:200]


def outcome_of(code, output, name):
    """One run's outcome, the kind of crash when it crashed, and its message."""
    timed_out = TIMED_OUT.search(output)
    if timed_out is not None:
        return "timeout", None, timed_out.group(1)[:200]
    if re.search(rf"^=== RUN   {name}$", output, re.MULTILINE) is None:
        return "absent", None, None
    if re.search(rf"^\s*--- SKIP: {name} ", output, re.MULTILINE):
        return "errored", "Skipped", last_message(output)
    if code == 0:
        return "passed", None, None
    crashed = PANIC.search(output)
    if crashed is not None:
        return "failed", crashed.group(1), crashed.group(2)[:200]
    return "failed", None, last_message(output)


def replaced(document, module, names):
    """The modules of the repository a build in one of them takes from the tree: itself, and each that its go.mod
    replaces with a directory. Any other comes from the module cache as it was published, with other lines."""
    targets = {os.path.normpath(os.path.join(module or ".", found["New"]["Path"])) for found in document.get("Replace") or [] if "Version" not in found["New"]}
    return {directory for directory in names if directory == module or os.path.normpath(directory or ".") in targets}


def tree_path(name, names, local):
    """A profile's file, named by import path, as a path in the tree, or None when it was not built from the tree."""
    holding = [(module, directory) for directory, module in names.items() if name.startswith(f"{module}/")]
    if not holding:
        return None
    module, directory = max(holding, key=lambda item: len(item[0]))
    if directory not in local:
        return None
    return os.path.normpath(os.path.join(directory, name[len(module) + 1:]))


def ranges_of(lines):
    found = []
    for line in sorted(lines):
        if found and line == found[-1][1] + 1:
            found[-1][1] = line
        else:
            found.append([line, line])
    return found


def covered(profile, names, local, tree):
    """The lines of code each covered block spans, by path, without blank lines and lines that hold only a comment."""
    lines = {}
    for entry in profile.splitlines():
        found = PROFILE_LINE.match(entry)
        if found is None or found.group(4) == "0":
            continue
        path = tree_path(found.group(1), names, local)
        if path is not None:
            lines.setdefault(path, set()).update(range(int(found.group(2)), int(found.group(3)) + 1))
    result = {}
    for path, spanned in sorted(lines.items()):
        texts = read(os.path.join(tree, path)).splitlines()
        code = {line for line in spanned if texts[line - 1].strip() and not texts[line - 1].lstrip().startswith("//")}
        if code:
            result[path] = ranges_of(code)
    return result


def environment():
    found = dict(os.environ)
    found.update({
        "HOME": f"{BUILD}/home",
        "TMPDIR": f"{BUILD}/tmp",
        "GOCACHE": CACHE,
        "GOTMPDIR": f"{BUILD}/tmp",
        "GOMODCACHE": "/modules",
        "GOFLAGS": "-mod=mod",
        "GOPROXY": "off",
        "GOSUMDB": "off",
        "GOWORK": "off",
        "GOTOOLCHAIN": "local",
    })
    return found


def finished(command, directory, variables, seconds):
    """A command's exit code and output, or None when it ran past its time. Its whole process group ends with it."""
    process = subprocess.Popen(command, cwd=directory, env=variables, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        output, _ = process.communicate(timeout=max(1, seconds))
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        return None
    return process.returncode, output.decode("utf-8", "replace")


def package_argument(package, module):
    """A package's directory as `go` takes it from its module's directory. Either is empty at the repository's root."""
    return f"./{os.path.relpath(package or '.', module or '.')}"


def local_modules(module, names):
    code, output = finished(["go", "mod", "edit", "-json"], os.path.join(BUILD, "tree", module), environment(), GRACE_SECONDS)
    if code != 0:
        return {module}
    return replaced(json.loads(output), module, names)


def compiled(package, module, names, binary, deadline):
    patterns = ",".join(f"{names[directory]}/..." for directory in sorted(local_modules(module, names)))
    command = ["go", "test", "-c", "-vet=off", "-gcflags=-e", "-cover", f"-coverpkg={patterns}", "-o", binary, package_argument(package, module)]
    return finished(command, os.path.join(BUILD, "tree", module), environment(), deadline - time.monotonic())


def result(node, outcome, exception, detail, used):
    return {"node": node, "outcome": outcome, "exception": exception, "detail": detail, "used": used}


def run_test(node, binary, names, local, test_seconds, deadline):
    path, test = node.split("::", 1)
    directory = os.path.join(BUILD, "tree", os.path.dirname(path))
    chosen = selector(directory, os.path.basename(path), test)
    if chosen is None:
        return result(node, "harness_error", None, f"no test function of the package runs {test}", {})
    if time.monotonic() >= deadline:
        return result(node, "timeout", None, "the batch ran past its time limit", {})
    pattern, name = chosen
    with tempfile.TemporaryDirectory(dir=f"{BUILD}/tmp") as scratch:
        profile = os.path.join(scratch, "cover.out")
        variables = environment()
        variables["TMPDIR"] = scratch
        command = [binary, f"-test.run={pattern}", "-test.v", "-test.count=1", f"-test.timeout={test_seconds}s", f"-test.coverprofile={profile}"]
        ran = finished(command, directory, variables, test_seconds + GRACE_SECONDS)
        if ran is None:
            return result(node, "timeout", None, "the test ran past its time limit", {})
        code, output = ran
        used = {}
        if os.path.exists(profile):
            used = covered(read(profile), names, local, os.path.join(BUILD, "tree"))
    return result(node, *outcome_of(code, output, name), used)


def package_results(package, nodes, request, built, binary, deadline):
    """Each test's result in every repeat, for the tests of one package, from how its compilation ended."""
    repeats, names = request["repeats"], request["names"]
    module = request["directories"][nodes[0]]
    if built is None:
        return [[result(node, "timeout", None, "the package's tests did not compile in time", {}) for node in nodes]] * repeats
    code, output = built
    if code != 0:
        broken = build_errors(output, module)
        return [[result(node, *build_failure(node, broken, output, names), {}) for node in nodes]] * repeats
    if not os.path.exists(binary):
        return [[result(node, "absent", None, None, {}) for node in nodes]] * repeats
    local = local_modules(module, names)
    return [[run_test(node, binary, names, local, request["test_seconds"], deadline) for node in nodes] for _ in range(repeats)]


def packages_of(request):
    """The requested tests by package, and where each package's binary goes."""
    packages = {}
    for node in request["nodes"]:
        packages.setdefault(os.path.dirname(node.split("::", 1)[0]), []).append(node)
    return [(package, nodes, os.path.join(BUILD, f"tests{index}.bin")) for index, (package, nodes) in enumerate(sorted(packages.items()))]


def make_room(limit):
    """Empties the build cache once it holds more than `limit` bytes."""
    held = sum(os.lstat(os.path.join(root, name)).st_size for root, _, files in os.walk(CACHE) for name in files)
    if held > limit:
        for name in os.listdir(CACHE):
            path = os.path.join(CACHE, name)
            if os.path.isdir(path):
                shutil.rmtree(path)
            else:
                os.remove(path)


def compile_packages(request):
    deadline = time.monotonic() + request["compile_seconds"]
    make_room(request["cache_bytes"])
    for name in ("home", "tmp"):
        os.makedirs(os.path.join(BUILD, name), exist_ok=True)
    shutil.copytree(TREE, os.path.join(BUILD, "tree"), symlinks=True)
    built = {package: compiled(package, request["directories"][nodes[0]], request["names"], binary, deadline) for package, nodes, binary in packages_of(request)}
    with open(COMPILED, "w", encoding="utf-8") as handle:
        json.dump(built, handle)


def run_packages(request):
    with open(COMPILED, encoding="utf-8") as handle:
        built = json.load(handle)
    deadline = time.monotonic() + request["batch_seconds"]
    runs = [[] for _ in range(request["repeats"])]
    for package, nodes, binary in packages_of(request):
        found = package_results(package, nodes, request, built[package], binary, deadline)
        for run, results in zip(runs, found):
            run.extend(results)
    sys.stdout.write(json.dumps({"runs": [{"results": run} for run in runs]}, sort_keys=True))


def main():
    with open(REQUEST) as handle:
        request = json.load(handle)
    if sys.argv[1] == "compile":
        compile_packages(request)
    else:
        run_packages(request)
    return 0


if __name__ == "__main__":
    sys.exit(main())
