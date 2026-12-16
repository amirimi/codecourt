"""The pytest plugin of the tier-2 sandbox. It keeps only the requested test functions, runs each under a line trace
limited to the revision's own files, stops a test at its time limit, and writes one result per requested function.

It runs inside the project's environment, on any interpreter from 3.8, against any pytest from 3.0, so it uses only
the hooks those share. Configuration comes from the environment the runner sets:

    CURATOR_TRACE_REQUEST   the request file: {"nodes": [...], "overlay": [...], "test_seconds": n}
    CURATOR_TRACE_ROOT      the revision's tree
    CURATOR_TRACE_OUT       where the results are written
"""

import json
import os
import re
import signal
import sys
import threading

import pytest


ADDRESS = re.compile(r"0x[0-9a-fA-F]+")
FINAL_ERROR = re.compile(r"^E\s+([A-Za-z_][\w.]*)(?::\s*(.*))?$")
DETAIL_CHARACTERS = 200


class CuratorTimeout(Exception):
    pass


def base_node(nodeid):
    return nodeid.replace("::()", "").split("[", 1)[0]


def first_line(value):
    text = ADDRESS.sub("0x?", str(value)).strip()
    if not text:
        return None
    return text.splitlines()[0][:DETAIL_CHARACTERS]


def ranges(lines):
    found = []
    for line in sorted(lines):
        if found and line == found[-1][1] + 1:
            found[-1][1] = line
        else:
            found.append([line, line])
    return found


class Tracer:
    def __init__(self, root, overlay):
        self.root = os.path.realpath(root) + os.sep
        self.overlay = set(overlay)
        self.decided = {}
        self.lines = {}

    def relative(self, filename):
        """The revision's own file a code object comes from. It runs inside the test, so it reads the path as text: a
        project's tests may refuse any call that touches the file system."""
        if filename in self.decided:
            return self.decided[filename]
        found = None
        path = os.path.normpath(os.path.join(self.root, filename))
        if not filename.startswith("<") and path.startswith(self.root):
            relative = path[len(self.root):].replace(os.sep, "/")
            if relative not in self.overlay:
                found = relative
        self.decided[filename] = found
        return found

    def global_trace(self, frame, event, argument):
        if event != "call":
            return None
        path = self.relative(frame.f_code.co_filename)
        if path is None:
            return None
        seen = self.lines.setdefault(path, set())

        def local_trace(frame, event, argument):
            if event == "line":
                seen.add(frame.f_lineno)
            return local_trace

        return local_trace

    def start(self):
        self.lines = {}
        threading.settrace(self.global_trace)
        sys.settrace(self.global_trace)

    def stop(self):
        sys.settrace(None)
        threading.settrace(None)
        return {path: ranges(lines) for path, lines in sorted(self.lines.items()) if lines}


class Results:
    def __init__(self, nodes):
        self.nodes = list(nodes)
        self.items = {}
        self.collect_errors = {}

    def item(self, nodeid):
        node = base_node(nodeid)
        entry = self.items.get(node)
        if entry is None:
            entry = {"outcome": "passed", "exception": None, "detail": None, "used": {}}
            self.items[node] = entry
        return entry

    def record(self, nodeid, outcome, exception, detail):
        entry = self.item(nodeid)
        rank = {"passed": 0, "errored": 1, "timeout": 2, "failed": 3}
        if rank[outcome] > rank[entry["outcome"]]:
            entry["outcome"] = outcome
            entry["exception"] = exception
            entry["detail"] = detail

    def used(self, nodeid, found):
        entry = self.item(nodeid)
        for path, spans in found.items():
            merged = set()
            for start, end in entry["used"].get(path, []) + spans:
                merged.update(range(start, end + 1))
            entry["used"][path] = ranges(merged)

    def document(self):
        results = []
        for node in self.nodes:
            path = node.split("::", 1)[0]
            if node in self.items:
                entry = dict(self.items[node])
            elif path in self.collect_errors:
                exception, detail = self.collect_errors[path]
                entry = {"outcome": "errored", "exception": exception, "detail": detail, "used": {}}
            else:
                entry = {"outcome": "absent", "exception": None, "detail": None, "used": {}}
            entry["node"] = node
            results.append(entry)
        return {"results": results}


def collect_error(text):
    found = (None, None)
    for line in text.splitlines():
        matched = FINAL_ERROR.match(line.strip())
        if matched is not None:
            found = (matched.group(1).split(".")[-1], first_line(matched.group(2) or ""))
    return found


class Plugin:
    def __init__(self, request, root, out):
        self.wanted = set(request["nodes"])
        self.seconds = int(request["test_seconds"])
        self.results = Results(request["nodes"])
        self.tracer = Tracer(root, request["overlay"])
        self.out = out

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(self, session, config, items):
        kept = [item for item in items if base_node(item.nodeid) in self.wanted]
        items[:] = kept

    def pytest_collectreport(self, report):
        if report.failed:
            path = base_node(report.nodeid).split("::", 1)[0]
            self.results.collect_errors[path] = collect_error(str(report.longrepr))

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(self, item, nextitem):
        def expire(signum, frame):
            raise CuratorTimeout(f"the test ran past {self.seconds} seconds")

        previous = signal.signal(signal.SIGALRM, expire)
        signal.setitimer(signal.ITIMER_REAL, self.seconds)
        self.tracer.start()
        try:
            yield
        finally:
            found = self.tracer.stop()
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
            self.results.used(item.nodeid, found)

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item, call):
        outcome = yield
        report = outcome.get_result()
        self.results.item(item.nodeid)
        excinfo = call.excinfo
        if excinfo is None:
            return
        exception = excinfo.type.__name__
        detail = first_line(excinfo.value)
        if exception == "CuratorTimeout":
            self.results.record(item.nodeid, "timeout", exception, detail)
        elif report.skipped:
            self.results.record(item.nodeid, "errored", "Skipped", detail)
        elif call.when == "call":
            self.results.record(item.nodeid, "failed", exception, detail)
        else:
            self.results.record(item.nodeid, "errored", exception, detail)

    def pytest_sessionfinish(self, session, exitstatus):
        with open(self.out, "w") as handle:
            json.dump(self.results.document(), handle, sort_keys=True)


def pytest_configure(config):
    with open(os.environ["CURATOR_TRACE_REQUEST"]) as handle:
        request = json.load(handle)
    plugin = Plugin(request, os.environ["CURATOR_TRACE_ROOT"], os.environ["CURATOR_TRACE_OUT"])
    config.pluginmanager.register(plugin, "curator_trace_results")
