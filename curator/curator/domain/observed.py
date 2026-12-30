"""What an observation says, for either tier: whether it decides, which lines it ran, and which file a probe targets.

A deciding observation is a value or a passing test, or an exception or failing test whose exception a changed
signature, a missing name or a missing module would not give. A `TypeError` whose message is known counts as a changed
signature only when the message is about the call's arguments, since a test can fail on wrong data with one. A harness probe's executed lines are its target file's
traced lines. A test probe's are the lines `used` records in every file of the revision."""

from __future__ import annotations

import re
from typing import assert_never

from curator.domain.contracts import Episode, Observation, Probe


SIGNATURE_ERRORS = frozenset({"TypeError", "AttributeError", "NameError", "ImportError", "ModuleNotFoundError"})
SETTLED = ("value", "passed")
DECIDING = ("value", "raised", "passed", "failed")
ARGUMENT_MISMATCH = re.compile(r"positional argument|keyword argument|required argument|takes no arguments|arguments? but \d+")


def target_path(probe: Probe) -> str:
    """The file a harness probe's function lives in, or the test file a test probe runs."""
    return probe.target.split("::", 1)[0]


def signature_error(observation: Observation) -> bool:
    if observation.exception not in SIGNATURE_ERRORS:
        return False
    if observation.exception != "TypeError" or observation.detail is None:
        return True
    return ARGUMENT_MISMATCH.search(observation.detail) is not None


def deciding(observation: Observation) -> bool:
    if observation.outcome not in DECIDING:
        return False
    return observation.outcome in SETTLED or not signature_error(observation)


def same_value(left: Observation, right: Observation) -> bool:
    return (left.outcome, left.value, left.exception) == (right.outcome, right.value, right.exception)


def repeated(observations: tuple[Observation, ...], repeats: int) -> tuple[Observation, ...]:
    """The observations enough runs agreed on. One with fewer is unobserved, as it is in a table's cell."""
    return tuple(observation for observation in observations if observation.repeats >= repeats)


def unrepeated(episode: Episode, repeats: int) -> tuple[Observation, ...]:
    """The discriminating probes' observations at the revisions the episode's cuts compare that too few runs agreed
    on. Gate E2 and the case's evidence check refuse every journey that rests on one."""
    compared = {revision for cut in episode.cuts if cut.code is not None for revision in (cut.code.base, cut.code.reviewed)}
    depended = tuple(item for item in episode.observations if item.probe_id in episode.discriminating and item.revision in compared)
    settled = repeated(depended, repeats)
    return tuple(item for item in depended if item not in settled)


def expanded(ranges: tuple[tuple[int, int], ...]) -> frozenset[int]:
    return frozenset(line for start, end in ranges for line in range(start, end + 1))


def executed(probe: Probe, observation: Observation) -> dict[str, frozenset[int]]:
    """The upstream lines one observation ran, by file."""
    match probe.tier:
        case "harness":
            return {target_path(probe): frozenset(observation.lines)}
        case "tests":
            return {path: expanded(ranges) for path, ranges in observation.used.items()}
        case other:
            assert_never(other)


def executed_texts(blob: str, lines: frozenset[int]) -> dict[int, str]:
    upstream = blob.splitlines()
    return {line: upstream[line - 1] for line in lines if 1 <= line <= len(upstream)}


def ran_differently(ran: dict[int, str], other: dict[int, str]) -> set[int]:
    """The lines one run executed whose text the other run never executed (gate E7)."""
    texts = set(other.values())
    return {line for line, text in ran.items() if text not in texts}
