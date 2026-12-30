"""The evidence check of a curated CodeCourt case. The curator copies these bytes unchanged into every case folder as
`evidence/check.py`, and `probes.json` beside it names the tier its evidence came from.

For the harness tier, CodeCourt's harness runs the case's probes against the case's own files, side by side, and every
outcome, value and exception must equal the one recorded when the case was built. For the tests tier, the project's
tests cannot run on the case alone. The check then holds the case to what the curator proved upstream: each shown
file has the bytes the curator cut from the upstream blobs, every recorded test result agreed across at least two
runs, and each test gave a different result on the two sides, by its outcome or by the exception or
message it failed with."""

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HARNESS = Path("app") / "evidence_harness.py"
COMPARED = ("outcome", "value", "exception")
TEST_RESULT = ("outcome", "exception", "detail")
HARNESS_SECONDS = 120
AGREEING_RUNS = 2


def repository_root(case: Path) -> Path:
    """The CodeCourt checkout holding the harness: above the case, or above the directory the check runs from."""
    here = Path.cwd().resolve()
    for folder in (case.resolve(), *case.resolve().parents, here, *here.parents):
        if (folder / HARNESS).is_file():
            return folder
    raise AssertionError(f"No folder above {case} or {here} holds {HARNESS}.")


def harness_results(root: Path, case: Path, probes: Path, files: dict) -> dict:
    command = [sys.executable, "-I", str(root / HARNESS), str(probes), str(case)]
    command.extend(f"{upstream}={local}" for upstream, local in files.items())
    finished = subprocess.run(command, capture_output=True, text=True, timeout=HARNESS_SECONDS, check=False)
    assert finished.returncode == 0, f"The harness failed: {finished.stderr.strip()}"
    return {result["probe_id"]: result for result in json.loads(finished.stdout)["results"]}


def run_harness(case: Path, recorded: dict) -> None:
    root = repository_root(case)
    with tempfile.TemporaryDirectory() as scratch:
        probes = Path(scratch) / "probes.json"
        probes.write_text(json.dumps({"stdlib_allow": recorded["stdlib_allow"], "probes": recorded["probes"]}))
        for side, expected in recorded["sides"].items():
            observed = harness_results(root, case, probes, expected["files"])
            for probe_id, values in expected["results"].items():
                assert probe_id in observed, f"The harness gave no result for {probe_id} on the {side} side."
                for field in COMPARED:
                    got, wanted = observed[probe_id][field], values[field]
                    assert got == wanted, f"{probe_id} gave {field} {got!r} on the {side} side, and {wanted!r} was recorded."


def run_tests(case: Path, recorded: dict) -> None:
    for side, expected in recorded["sides"].items():
        for local, digest in expected["files"].items():
            got = hashlib.sha256((case / local).read_text().encode()).hexdigest()
            assert got == digest, f"{local} no longer holds the bytes cut from upstream for the {side} side."
        for probe_id, result in expected["results"].items():
            assert result["repeats"] >= AGREEING_RUNS, f"{probe_id} agreed in {result['repeats']} runs on the {side} side."
    before, after = recorded["sides"]["before"]["results"], recorded["sides"]["after"]["results"]
    for probe in recorded["probes"]:
        differs = any(before[probe["id"]][field] != after[probe["id"]][field] for field in TEST_RESULT)
        assert differs, f"{probe['target']} gave the same result on both sides."


def run(case: Path) -> None:
    recorded = json.loads((case / "evidence" / "probes.json").read_text())
    if recorded["tier"] == "harness":
        run_harness(case, recorded)
    elif recorded["tier"] == "tests":
        run_tests(case, recorded)
    else:
        raise AssertionError(f"probes.json names the unknown tier {recorded['tier']!r}.")
