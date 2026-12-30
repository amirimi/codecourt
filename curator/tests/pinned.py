"""The CodeCourt checkout the suite reads, pinned to the catalogue its frozen builds read. Every file links to the real
checkout except the fixtures, which are a copy without any track after a family's first, without that track's cases and
without the move of one CodeCourt has retired, and the journey stats, rewritten for that copy. A challenge the curator delivers to `main` then changes no
expectation of the suite."""

from __future__ import annotations

import re
import shutil
from collections.abc import Iterable
from pathlib import Path, PurePosixPath

import yaml

from curator.adapters.codecourt_contract import Checkout
from curator.services.reference import without_cases
from curator.services.write import journey_stats

LATER_TRACK = re.compile(r"^(?P<family>.+)-(?P<number>[2-9]|[1-9][0-9]+)$")


def later_tracks(keys: Iterable[str], listed: list[str]) -> tuple[str, ...]:
    """The keys that are a listed track's key with a number of 2 or more after it."""
    return tuple(key for key in keys if (found := LATER_TRACK.match(key)) is not None and found["family"] in listed)


def without_later_tracks(tree: Path) -> None:
    listing = tree / "journeys.yaml"
    document = yaml.safe_load(listing.read_text())
    listed, moved = document["journeys"], document["moved"]
    later, retired = later_tracks(listed, listed), later_tracks(moved, listed)
    cases = tuple(key for track in later for key in yaml.safe_load((tree / "journeys" / f"{track}.yaml").read_text())["cases"])
    without_cases(tree, cases)
    for track in later:
        (tree / "journeys" / f"{track}.yaml").unlink()
    document["journeys"] = [key for key in listed if key not in later]
    document["moved"] = {key: current for key, current in moved.items() if key not in retired}
    listing.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=120))


def linked_except(source: Path, target: Path, kept: tuple[PurePosixPath, ...]) -> None:
    """Link every entry of `source` into `target`, descending along each of `kept`, whose own entries are left out."""
    target.mkdir(parents=True, exist_ok=True)
    heads = {path.parts[0] for path in kept}
    for entry in sorted(source.iterdir()):
        if entry.name not in heads:
            (target / entry.name).symlink_to(entry)
            continue
        below = tuple(PurePosixPath(*path.parts[1:]) for path in kept if path.parts[0] == entry.name and len(path.parts) > 1)
        if below:
            linked_except(entry, target / entry.name, below)


def pinned_checkout(real: Checkout, root: Path) -> Checkout:
    fixtures, stats = PurePosixPath(real.contract.fixtures), PurePosixPath(real.contract.journey_stats)
    linked_except(real.root, root, (fixtures, stats))
    shutil.copytree(real.fixtures(), root / fixtures)
    shutil.copy(real.root / stats, root / stats)
    pinned = Checkout(root=root, contract=real.contract)
    without_later_tracks(pinned.fixtures())
    journey_stats(pinned.fixtures(), root / stats)
    return pinned
