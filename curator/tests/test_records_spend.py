"""A run's recorded spend: the builds' costs, or for a delivery, which builds nothing, what its fresh model calls cost."""

from datetime import UTC, datetime

from curator.commands.records import calls_cost
from curator.domain.contracts import ZERO_USAGE
from curator.domain.runs import ModelCall


def call(cost: float) -> ModelCall:
    return ModelCall(stage="search_copy", block="search_copy", prefix_sha256="x", started_at=datetime(2026, 12, 10, tzinfo=UTC), answered=True, usage=ZERO_USAGE.model_copy(update={"cost_usd": cost}))


def test_a_delivery_s_spend_is_what_its_fresh_calls_cost():
    assert calls_cost((call(0.25), call(0.5))) == 0.75
    assert calls_cost(()) == 0.0
