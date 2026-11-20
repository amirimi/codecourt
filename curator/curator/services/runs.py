"""Run records: the fixture tree a run started from, the cases it wrote, its journeys, and the lines `curator status`
prints. The command line assembles a `RunManifest` from these and the store keeps it."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Literal

from curator.domain.runs import CaseRecord, JourneyRecord, RunManifest
from curator.services.build import BuildReport, Journey
from curator.services.ports import Store

SKIPPED = "__pycache__"


def tree_files(root: Path) -> list[Path]:
    return [path for path in sorted(root.rglob("*")) if path.is_file() and SKIPPED not in path.parts]


def tree_snapshot(store: Store, tree: Path) -> str:
    """The tree's files as store objects, listed in one more object whose hash names the snapshot."""
    listing = {str(path.relative_to(tree)): store.put_object(path.read_bytes()) for path in tree_files(tree)}
    return store.put_object(json.dumps(listing, sort_keys=True).encode())


def restore_tree(store: Store, snapshot: str, root: Path) -> Path:
    listing = json.loads(store.get_object(snapshot))
    assert isinstance(listing, dict), f"the snapshot {snapshot} lists no files"
    for relative, sha256 in listing.items():
        assert ".." not in PurePosixPath(relative).parts, f"{relative} leaves the tree"
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(store.get_object(sha256))
    return root


def case_record(tree: Path, key: str) -> CaseRecord:
    folder = tree / "cases" / key
    return CaseRecord(key=key, files={str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest() for path in tree_files(folder)})


def journey_reason(journey: Journey) -> str:
    if journey.stopped is not None:
        return f"{journey.stopped.reason} at {journey.stopped.stage}: {journey.stopped.detail}"
    if journey.unrendered is not None:
        return f"unrendered: {journey.unrendered.reason} ({journey.unrendered.detail})"
    failed = [gate.id for gate in journey.gates if not gate.passed]
    if failed:
        return f"gates failed: {', '.join(failed)}"
    return "every gate passed"


def journey_records(report: BuildReport) -> tuple[JourneyRecord, ...]:
    records = []
    for journey in report.journeys:
        outcome: Literal["written", "stopped"] = "stopped"
        if journey.passed and report.written is not None:
            outcome = "written"
        flags = tuple(flag.flag for flag in journey.flags)
        records.append(JourneyRecord(seed=report.seed, family=journey.family, outcome=outcome, reason=journey_reason(journey), flags=flags))
    return tuple(records)


def written_keys(reports: Iterable[BuildReport]) -> tuple[str, ...]:
    return tuple(journey.draft.key for report in reports if report.written is not None for journey in report.delivered() if journey.draft is not None)


def files_sha256(texts: Iterable[bytes]) -> str:
    digest = hashlib.sha256()
    for text in texts:
        digest.update(hashlib.sha256(text).digest())
    return digest.hexdigest()


def manifest_lines(manifest: RunManifest) -> list[str]:
    mode = "live"
    if not manifest.live:
        mode = "replayed"
    lines = [
        f"{manifest.id}\t{manifest.command}\t{mode}\t{manifest.started_at.isoformat()}",
        f"  spent {manifest.spent_usd:.4f} of {manifest.cap_usd:.2f} US dollars on {manifest.model}",
        f"  policy {manifest.policy_sha256[:12]}, prompts {manifest.prompts_sha256[:12]}, case format {manifest.case_format}",
    ]
    if manifest.replays is not None:
        lines.append(f"  replays {manifest.replays}")
    for candidate in manifest.candidates:
        subject = candidate.subject[:8]
        if candidate.function is None:
            subject = candidate.subject
        lines.append(f"  {subject}\t{candidate.outcome}\t{candidate.reason}")
    for journey in manifest.journeys:
        flagged = ""
        if journey.flags:
            flagged = f" (flags: {', '.join(journey.flags)})"
        lines.append(f"  {journey.seed} {journey.family}\t{journey.outcome}\t{journey.reason}{flagged}")
    for case in manifest.cases:
        lines.append(f"  wrote {case.key}")
    return lines


def status_lines(manifests: Iterable[RunManifest]) -> list[str]:
    lines = [line for manifest in manifests for line in manifest_lines(manifest)]
    if not lines:
        return ["the store holds no run"]
    return lines


def replay_differences(original: RunManifest, replayed: RunManifest) -> list[str]:
    """Each way the replay's written cases differ from the original's, byte for byte."""
    before = {case.key: case.files for case in original.cases}
    after = {case.key: case.files for case in replayed.cases}
    problems = [f"{key} was not written again" for key in sorted(before.keys() - after.keys())]
    problems += [f"{key} was written only by the replay" for key in sorted(after.keys() - before.keys())]
    for key in sorted(before.keys() & after.keys()):
        for path in sorted(before[key].keys() | after[key].keys()):
            if before[key].get(path) != after[key].get(path):
                problems.append(f"{key}/{path} differs")
    return problems
