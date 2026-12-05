"""Zero-model spike, part 2: one function's behaviour table. Every input the project's tests pass to
`should_strip_auth` today, observed with the first-tier harness at each commit that changed the function and at the
commit before the first one. A cell that flips between neighbouring revisions marks a behaviour change.
Usage: table.py <bare clone> <lineage json>"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

from curator.adapters.git_objects import LiveGit
from curator.adapters.sandbox import DockerSandbox
from curator.commands.wiring import policy_and_profile
from curator.domain.contracts import Probe
from curator.domain.proposal import added_lines, proposed_calls
from curator.services.observe import PackageFiles, observe, probe_id

MEMBER = "should_strip_auth"
KEY_SUFFIX = "::SessionRedirectMixin.should_strip_auth"


def git(clone: str, *arguments: str) -> str:
    return subprocess.run(["git", "--git-dir", clone, *arguments], capture_output=True, text=True, check=True).stdout


def diff_inputs(clone: str, commits: list[str]) -> list[tuple[str, str]]:
    """Every literal pair the commits' own test changes pass to the function, by the curator's probe proposal."""
    found: list[tuple[str, str]] = []
    for sha in commits:
        paths = [path for path in git(clone, "show", "--format=", "--name-only", sha).splitlines() if "test" in path and path.endswith(".py")]
        for path in paths:
            after = subprocess.run(["git", "--git-dir", clone, "show", f"{sha}:{path}"], capture_output=True, text=True, check=False).stdout
            before = subprocess.run(["git", "--git-dir", clone, "show", f"{sha}^:{path}"], capture_output=True, text=True, check=False).stdout or None
            if not after:
                continue
            for call in proposed_calls(after, {MEMBER: MEMBER}, added_lines(before, after), 200):
                pair = tuple(call.args)
                if call.added and len(pair) == 2 and all(isinstance(value, str) for value in pair) and pair not in found:
                    found.append(pair)
    return found


def creation(clone: str, path: str) -> str:
    """The first commit on HEAD's history whose version of the file defines the function."""
    out = git(clone, "log", "--reverse", "--format=%H", "-S", f"def {MEMBER}", "HEAD", "--", path, path.removeprefix("src/"))
    return out.split()[0]


def sessions_path(clone: str, revision: str) -> str:
    names = git(clone, "ls-tree", "-r", "--name-only", revision).splitlines()
    return next(name for name in names if name.endswith("requests/sessions.py") and "test" not in name)


def main(clone: str, lineage: str) -> None:
    changes = json.loads(Path(lineage).read_text())
    key = next(name for name in changes if name.endswith(KEY_SUFFIX))
    shas = [item["sha"] for item in changes[key]]
    created = creation(clone, sessions_path(clone, "HEAD"))
    full = [created, *(git(clone, "rev-parse", sha).strip() for sha in shas)]
    first_parent = git(clone, "rev-parse", f"{created}^").strip()
    revisions = [first_parent, *full]
    policy, profile = policy_and_profile("psf-requests")
    sandbox = DockerSandbox.from_policy(policy.sandbox, profile.stdlib_allow)
    files = PackageFiles(git=LiveGit(Path(clone)), roots=profile.package_roots)
    inputs = diff_inputs(clone, full)
    table: dict[str, dict[str, str]] = {}
    for revision in revisions:
        target = f"{sessions_path(clone, revision)}{KEY_SUFFIX}"
        probes = tuple(Probe(id=probe_id(target, pair, "return"), tier="harness", target=target, args=pair, self_attrs={}, read="return", asserted=None, origin="generated", origin_ref=None, overlay=None) for pair in inputs)
        for probe, found in zip(probes, observe(probes, (revision,), sandbox, files), strict=True):
            cell = found.outcome
            if found.outcome == "value":
                cell = json.dumps(found.value)
            elif found.outcome == "raised":
                cell = f"raises {found.exception}"
            table.setdefault(f"{probe.args[0]} -> {probe.args[1]}", {})[revision[:8]] = cell
    subjects = {item["sha"]: f"{item['when']} {item['subject']}" for item in changes[key]}
    print("revisions:", " | ".join([f"{first_parent[:8]} (before)", f"{created[:8]} (created)", *(f"{sha} {subjects[sha]}" for sha in shas)]))
    flips = 0
    for row, cells in table.items():
        values = [cells[revision[:8]] for revision in revisions]
        changed = [index for index in range(1, len(values)) if values[index] != values[index - 1]]
        flips += len(changed)
        print(f"{row}: {' '.join(values)}  flips at {[revisions[index][:8] for index in changed]}")
    print(f"inputs {len(inputs)}, revisions {len(revisions)}, flipped cells {flips}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
