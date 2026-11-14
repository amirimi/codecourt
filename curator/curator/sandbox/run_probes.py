"""The sandbox entry point. Reads the batch mounted read-only at /work and runs the harness on it once.

/work/batch.json holds {"files": {"<upstream path>": "<file under /work>"}}, and /work/probes.json is the harness's
PROBES_JSON. The harness's JSON is written to stdout unchanged, and nothing else is."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


WORK = Path("/work")
HARNESS = Path(__file__).with_name("evidence_harness.py")
BATCH_SECONDS = 110


def arguments() -> list[str]:
    batch = json.loads((WORK / "batch.json").read_text())
    pairs = [f"{upstream}={local}" for upstream, local in sorted(batch["files"].items())]
    return [sys.executable, "-I", "-B", str(HARNESS), str(WORK / "probes.json"), str(WORK), *pairs]


def main() -> int:
    try:
        finished = subprocess.run(arguments(), capture_output=True, timeout=BATCH_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        print("run_probes: the batch ran past its time limit", file=sys.stderr)
        return 3
    sys.stdout.buffer.write(finished.stdout)
    sys.stderr.buffer.write(finished.stderr[-4000:])
    return finished.returncode


if __name__ == "__main__":
    sys.exit(main())
