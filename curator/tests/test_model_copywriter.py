"""The model drafts each search entry from the page's own material, within the contract's limits. An answer past a
limit is asked once more with the overrun named, and a second overrun, a refusal or a broken answer stops the copy
with the reason."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from pydantic import BaseModel

from curator.domain.contracts import ZERO_USAGE, Usage
from curator.domain.search_copy import SearchEntry, SearchLimits
from curator.services.ports import CopyRefused, ModelRefused, ModelRequest
from curator.services.search_copy import ModelCopywriter

LIMITS = SearchLimits(title=60, description=155)
FITS = SearchEntry(title="Requests PR 7315: leading slashes sent unchanged", description="Requests stopped collapsing a leading double slash.")
LONG = SearchEntry(title="x" * 61, description="short")
USAGE = ZERO_USAGE


@dataclass
class Scripted:
    answers: list[SearchEntry | Exception]
    requests: list[ModelRequest] = field(default_factory=list)

    def ask(self, request: ModelRequest, output: type[BaseModel]) -> tuple[SearchEntry, Usage]:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer, USAGE


def test_the_case_material_goes_between_delimiters_and_a_fitting_answer_is_kept():
    model = Scripted([FITS])
    entry = ModelCopywriter(model=model, limits=LIMITS).draft("case", "title: Preserve leading slashes")
    assert entry == FITS
    assert model.requests[0].stage == "search_copy"
    assert "<case>\ntitle: Preserve leading slashes\n</case>" in model.requests[0].content
    assert "60 characters" in model.requests[0].content and "155 characters" in model.requests[0].content


def test_an_overrun_is_asked_again_with_the_overrun_named():
    model = Scripted([LONG, FITS])
    assert ModelCopywriter(model=model, limits=LIMITS).draft("journey", "key: requests-credentials-3") == FITS
    assert "the title runs 61 characters, past 60" in model.requests[1].tail


def test_a_second_overrun_stops_the_copy_with_the_overrun():
    with pytest.raises(CopyRefused, match="the title runs 61 characters, past 60"):
        ModelCopywriter(model=Scripted([LONG, LONG]), limits=LIMITS).draft("case", "title: x")


def test_a_refusal_stops_the_copy_with_its_reason():
    with pytest.raises(CopyRefused, match="declined"):
        ModelCopywriter(model=Scripted([ModelRefused("declined")]), limits=LIMITS).draft("case", "title: x")
