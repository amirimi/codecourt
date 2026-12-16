"""The tier-2 provisioning entry point. It resolves and installs an environment with uv, from wheels only, so no
package code runs while the container has network. The one exception is `source_builds`, the `name==version` pins
`policy.yaml` names: each may build from source, at that version and no other. It writes one JSON document to stdout
and nothing else.

    provision.py resolve    reads /work/spec.json {"python", "requirements", "exclude_newer", "source_builds"} and
                            prints {"status", "pins", "dropped", "detail"}
    provision.py install    reads /work/lock.json {"python", "pins", "source_builds"} and installs exactly those pins
                            into /env

`exclude_newer` is a date, and everything published up to its end in UTC is admitted.

Resolution first tries every requirement at once. When that fails it keeps pytest, then adds each other requirement
in order and keeps those that still resolve, so one requirement with no wheel for the interpreter costs only the tests
that import it."""

import datetime
import json
import os
import subprocess
import sys
import tempfile

WORK = "/work"
ENVIRONMENT = "/env"
RUNNER = "pytest"
UV_SECONDS = 300


def interpreter(version):
    finished = subprocess.run(["uv", "python", "find", version], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if finished.returncode != 0:
        raise SystemExit(f"uv holds no interpreter {version}")
    return finished.stdout.decode().strip()


def build_options(source_builds):
    """Wheels only, except for the packages that may build from source."""
    options = ["--only-binary", ":all:"]
    for pin in source_builds:
        options.extend(["--no-binary", pin.split("==", 1)[0]])
    return options


def write_lines(directory, name, lines):
    path = os.path.join(directory, name)
    with open(path, "w") as handle:
        handle.write("\n".join(lines) + "\n")
    return path


def cutoff(exclude_newer):
    following = datetime.date.fromisoformat(exclude_newer) + datetime.timedelta(days=1)
    return f"{following.isoformat()}T00:00:00Z"


def compile_pins(python, requirements, exclude_newer, source_builds):
    with tempfile.TemporaryDirectory() as scratch:
        source = write_lines(scratch, "requirements.in", requirements)
        constraints = write_lines(scratch, "constraints.txt", source_builds)
        target = os.path.join(scratch, "requirements.txt")
        command = [
            "uv", "pip", "compile", source,
            "--python", python,
            "--exclude-newer", cutoff(exclude_newer),
            "--constraints", constraints,
            *build_options(source_builds),
            "--no-header", "--no-annotate", "--quiet",
            "--output-file", target,
        ]
        finished = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=UV_SECONDS, check=False)
        if finished.returncode != 0:
            return None, finished.stderr.decode("utf-8", "replace").strip()[-600:]
        with open(target) as handle:
            pins = [line.strip() for line in handle if line.strip() and not line.startswith("#")]
        return pins, ""


def resolve(spec):
    python = interpreter(spec["python"])
    requirements = list(spec["requirements"])
    pins, detail = compile_pins(python, requirements, spec["exclude_newer"], spec["source_builds"])
    if pins is not None:
        return {"status": "resolved", "pins": pins, "dropped": [], "detail": ""}
    kept = [RUNNER]
    pins, first = compile_pins(python, kept, spec["exclude_newer"], spec["source_builds"])
    if pins is None:
        return {"status": "unresolved", "pins": [], "dropped": requirements, "detail": first}
    dropped = []
    for requirement in requirements:
        if requirement == RUNNER:
            continue
        trial, _ = compile_pins(python, [*kept, requirement], spec["exclude_newer"], spec["source_builds"])
        if trial is None:
            dropped.append(requirement)
        else:
            kept.append(requirement)
            pins = trial
    return {"status": "resolved", "pins": pins, "dropped": dropped, "detail": detail}


def install(lock):
    python = interpreter(lock["python"])
    created = subprocess.run(["uv", "venv", "--quiet", "--python", python, ENVIRONMENT], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=UV_SECONDS, check=False)
    if created.returncode != 0:
        return {"status": "failed", "detail": created.stderr.decode("utf-8", "replace").strip()[-600:]}
    with tempfile.TemporaryDirectory() as scratch:
        pins = write_lines(scratch, "pins.txt", lock["pins"])
        constraints = write_lines(scratch, "constraints.txt", lock["source_builds"])
        command = ["uv", "pip", "install", "--quiet", "--python", os.path.join(ENVIRONMENT, "bin", "python"), "--no-deps", "--constraints", constraints, *build_options(lock["source_builds"]), "-r", pins]
        finished = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=UV_SECONDS, check=False)
    if finished.returncode != 0:
        return {"status": "failed", "detail": finished.stderr.decode("utf-8", "replace").strip()[-600:]}
    return {"status": "ready", "detail": ""}


def main():
    action = sys.argv[1]
    if action == "resolve":
        with open(os.path.join(WORK, "spec.json")) as handle:
            document = resolve(json.load(handle))
    elif action == "install":
        with open(os.path.join(WORK, "lock.json")) as handle:
            document = install(json.load(handle))
    else:
        raise SystemExit(f"unknown action {action}")
    sys.stdout.write(json.dumps(document, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
