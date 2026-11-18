"""Which investigation a challenge opens once its call is kept.

Each investigation names the case it opens from as its `challenge`. That name is the only link between the two, so
a case page offers the investigation's checks after the call, and the workbench leads back to the case.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.cases import authored_cases
from app.cases.model import AuthoredCase
from app.practice import Journey, PracticeError


def investigation_for(case_key: str) -> AuthoredCase | None:
    return next((case for case in authored_cases() if case.challenge == case_key), None)


def check_challenges(journeys: Sequence[Journey]) -> None:
    """Refuse an investigation whose challenge no journey holds, and a challenge two investigations name."""
    held = {case.key for journey in journeys for case in journey.cases}
    named = [case.challenge for case in authored_cases()]
    for case in authored_cases():
        if case.challenge not in held:
            raise PracticeError(f"The investigation {case.key} opens from {case.challenge}, which no journey holds.")
    repeated = sorted({key for key in named if named.count(key) > 1})
    if repeated:
        raise PracticeError(f"Two investigations open from {repeated[0]}.")
