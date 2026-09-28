from __future__ import annotations

from functools import cache
from pathlib import Path

from app.cases import cancellation, tenant_cache
from app.cases.model import AuthoredCase, load_authored_case


FIXTURES = Path(__file__).parent.parent / "fixtures"


@cache
def authored_cases() -> tuple[AuthoredCase, ...]:
    """Every authored case in the order Investigate lists them."""
    return (
        load_authored_case(FIXTURES / "cancellation", cancellation.LOGIC),
        load_authored_case(FIXTURES / "tenant_cache", tenant_cache.LOGIC),
    )


def find_case(key: str) -> AuthoredCase | None:
    return next((case for case in authored_cases() if case.key == key), None)
