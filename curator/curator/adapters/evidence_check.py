"""The evidence check of a curated LiCode case. LiCode's harness runs the case's probes against the case's own files,
side by side, and every outcome, value and exception must equal the one recorded in `probes.json` when the case was
built. The curator copies these bytes unchanged into every case folder as `evidence/check.py`."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HARNESS = Path("app") / "evidence_harness.py"
COMPARED = ("outcome", "value", "exception")
HARNESS_SECONDS = 120


def repository_root(case: Path) -> Path:
    """The LiCode checkout holding the harness: above the case, or above the directory the check runs from."""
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


def run(case: Path) -> None:
    recorded = json.loads((case / "evidence" / "probes.json").read_text())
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
