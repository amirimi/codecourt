"""A CodeCourt checkout as the curator sees it: the case contract at `app/case_contract.py`, loaded from the checkout by
its path, and the files that contract names. The curator reads nothing else of the checkout.

A checkout whose contract is missing, or whose case format this curator does not support, is refused before any work.
A supported contract that lacks a value or gives one of the wrong type is a bug in CodeCourt, so it fails an assertion.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

CONTRACT = Path("app") / "case_contract.py"
SUPPORTED_FORMATS = frozenset({1})


class ContractRefused(RuntimeError):
    pass


@dataclass(frozen=True)
class CaseContract:
    """The values of one supported case format, typed."""

    format: int
    python: str
    requirements: str
    evidence_harness: str
    check_module: str
    fixtures: str
    journey_stats: str
    search_copy: str
    delivered_paths: tuple[str, ...]
    delivery_tests: tuple[str, ...]
    delivery_test_filter: str
    cards_module: str
    frontend: str
    cards_renderer: str
    max_situation: int
    max_context: int
    max_context_sentences: int
    max_lesson: int
    max_sentences: int
    max_direction_label: int
    max_direction_detail: int
    max_echo: int
    max_tab: int
    max_event_title: int
    max_event_text: int
    max_aside: int
    max_quote: int
    max_quote_sentences: int
    max_search_title: int
    max_search_description: int
    sentence_count: Callable[[str], int]
    quote_sentences: Callable[[str], int]
    plain: Callable[[str], str]


@dataclass(frozen=True)
class Checkout:
    """A CodeCourt checkout at a supported case format."""

    root: Path
    contract: CaseContract

    def harness(self) -> Path:
        return self.root / self.contract.evidence_harness

    def requirements(self) -> Path:
        return self.root / self.contract.requirements

    def fixtures(self) -> Path:
        return self.root / self.contract.fixtures


def contract_module(path: Path) -> ModuleType:
    """The contract file executed as a module of its own, never added to `sys.modules`."""
    spec = importlib.util.spec_from_file_location("codecourt_case_contract", path)
    assert spec is not None and spec.loader is not None, f"{path} cannot be loaded as a module"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def number(values: dict[str, Any], name: str) -> int:
    value = values.get(name)
    assert isinstance(value, int), f"the case contract gives {name} as {value!r}, not a number"
    return value


def text(values: dict[str, Any], name: str) -> str:
    value = values.get(name)
    assert isinstance(value, str), f"the case contract gives {name} as {value!r}, not text"
    return value


def texts(values: dict[str, Any], name: str) -> tuple[str, ...]:
    value = values.get(name)
    assert isinstance(value, tuple) and all(isinstance(item, str) for item in value), f"the case contract gives {name} as {value!r}, not a tuple of text"
    return value


def rule(values: dict[str, Any], name: str) -> Callable[..., Any]:
    value = values.get(name)
    assert callable(value), f"the case contract gives {name} as {value!r}, not a function"
    return value


def case_format(values: dict[str, Any], root: Path) -> int:
    found = values.get("CASE_FORMAT")
    if not isinstance(found, int):
        raise ContractRefused(f"The CodeCourt checkout at {root} names no case format in {CONTRACT}.")
    if found not in SUPPORTED_FORMATS:
        supported = ", ".join(str(each) for each in sorted(SUPPORTED_FORMATS))
        raise ContractRefused(f"The CodeCourt checkout at {root} publishes case format {found}, and this curator supports case format {supported}.")
    return found


def read_contract(values: dict[str, Any], root: Path) -> CaseContract:
    return CaseContract(
        format=case_format(values, root),
        python=text(values, "PYTHON"),
        requirements=text(values, "REQUIREMENTS"),
        evidence_harness=text(values, "EVIDENCE_HARNESS"),
        check_module=text(values, "CHECK_MODULE"),
        fixtures=text(values, "FIXTURES"),
        journey_stats=text(values, "JOURNEY_STATS"),
        search_copy=text(values, "SEARCH_COPY"),
        delivered_paths=texts(values, "DELIVERED_PATHS"),
        delivery_tests=texts(values, "DELIVERY_TESTS"),
        delivery_test_filter=text(values, "DELIVERY_TEST_FILTER"),
        cards_module=text(values, "CARDS_MODULE"),
        frontend=text(values, "FRONTEND"),
        cards_renderer=text(values, "CARDS_RENDERER"),
        max_situation=number(values, "MAX_SITUATION"),
        max_context=number(values, "MAX_CONTEXT"),
        max_context_sentences=number(values, "MAX_CONTEXT_SENTENCES"),
        max_lesson=number(values, "MAX_LESSON"),
        max_sentences=number(values, "MAX_SENTENCES"),
        max_direction_label=number(values, "MAX_DIRECTION_LABEL"),
        max_direction_detail=number(values, "MAX_DIRECTION_DETAIL"),
        max_echo=number(values, "MAX_ECHO"),
        max_tab=number(values, "MAX_TAB"),
        max_event_title=number(values, "MAX_EVENT_TITLE"),
        max_event_text=number(values, "MAX_EVENT_TEXT"),
        max_aside=number(values, "MAX_ASIDE"),
        max_quote=number(values, "MAX_QUOTE"),
        max_quote_sentences=number(values, "MAX_QUOTE_SENTENCES"),
        max_search_title=number(values, "MAX_SEARCH_TITLE"),
        max_search_description=number(values, "MAX_SEARCH_DESCRIPTION"),
        sentence_count=rule(values, "sentence_count"),
        quote_sentences=rule(values, "quote_sentences"),
        plain=rule(values, "plain"),
    )


def open_checkout(root: Path) -> Checkout:
    """The checkout at `root` with its contract read, or `ContractRefused` naming why the curator cannot work with it."""
    resolved = root.resolve()
    path = resolved / CONTRACT
    if not path.is_file():
        raise ContractRefused(f"{resolved} holds no {CONTRACT}, so it is no CodeCourt checkout this curator can read.")
    return Checkout(root=resolved, contract=read_contract(vars(contract_module(path)), resolved))
