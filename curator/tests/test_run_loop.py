"""The development run's loop over ranked functions: it builds each until the money is spent, pauses the rest, and
ends at the model's usage limit with the function recorded as `model_limited` and the time the limit resets."""

from curator.commands.build import run_functions
from curator.services.funnel import FunctionReport
from curator.services.ports import ModelLimited
from curator.services.table import RepositoryBudgetSpent

KEYS = ("a.py::one", "a.py::two", "a.py::three")


def test_every_function_is_built_while_money_remains():
    ran = run_functions(lambda key, left: FunctionReport(function=key, barren="no_flip"), KEYS, 1.0)
    assert [report.function for report in ran.reports] == list(KEYS)
    assert ran.paused == () and ran.limited is None


def test_the_usage_limit_ends_the_run_and_records_the_function_with_its_reset_time():
    def build(key: str, left: float) -> FunctionReport:
        if key == KEYS[1]:
            raise ModelLimited("4:20am")
        return FunctionReport(function=key, barren="no_flip")

    ran = run_functions(build, KEYS, 1.0)
    assert [report.function for report in ran.reports] == [KEYS[0]]
    assert [(record.function, record.outcome) for record in ran.paused] == [(KEYS[1], "model_limited")]
    assert ran.limited == "4:20am"
    assert "4:20am" in ran.paused[0].reason


def test_a_spent_repository_budget_ends_the_run_as_budget_paused():
    def build(key: str, left: float) -> FunctionReport:
        raise RepositoryBudgetSpent("the repository's tables spent 10 of 10 sandbox seconds")

    ran = run_functions(build, KEYS, 1.0)
    assert [(record.function, record.outcome) for record in ran.paused] == [(KEYS[0], "budget_paused")]
    assert ran.limited is None
