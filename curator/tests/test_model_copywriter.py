"""The model drafts a case's search entry and a journey's words from the page's own material. An answer that breaks a
rule is asked once more with the problem named, and a second one, a refusal or a broken answer stops the copy
with the reason."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from pydantic import BaseModel

from curator.domain.contracts import ZERO_USAGE, Usage
from curator.domain.journey_copy import JourneyDraft
from curator.domain.search_copy import SearchEntry, SearchLimits
from curator.services.ports import CopyRefused, ModelRefused, ModelRequest
from curator.services.search_copy import ModelCopywriter

LIMITS = SearchLimits(title=60, description=155)
FITS = SearchEntry(title="Requests PR 7315: leading slashes sent unchanged", description="Requests stopped collapsing a leading double slash.")
LONG = SearchEntry(title="x" * 61, description="short")
USAGE = ZERO_USAGE


@dataclass
class Scripted:
    answers: list[BaseModel | Exception]
    requests: list[ModelRequest] = field(default_factory=list)

    def ask(self, request: ModelRequest, output: type[BaseModel]) -> tuple[BaseModel, Usage]:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer, USAGE


def test_the_case_material_goes_between_delimiters_and_a_fitting_answer_is_kept():
    model = Scripted([FITS])
    entry = ModelCopywriter(model=model, limits=LIMITS).case("title: Preserve leading slashes")
    assert entry == FITS
    assert model.requests[0].stage == "search_copy"
    assert "<case>\ntitle: Preserve leading slashes\n</case>" in model.requests[0].content
    assert "60 characters" in model.requests[0].content and "155 characters" in model.requests[0].content


def test_an_overrun_is_asked_again_with_the_overrun_named():
    model = Scripted([LONG, FITS])
    assert ModelCopywriter(model=model, limits=LIMITS).case("key: requests-7315") == FITS
    assert "the title runs 61 characters, past 60" in model.requests[1].tail


def test_a_second_overrun_stops_the_copy_with_the_overrun():
    with pytest.raises(CopyRefused, match="the title runs 61 characters, past 60"):
        ModelCopywriter(model=Scripted([LONG, LONG]), limits=LIMITS).case("title: x")


def test_a_refusal_stops_the_copy_with_its_reason():
    with pytest.raises(CopyRefused, match="declined"):
        ModelCopywriter(model=Scripted([ModelRefused("declined")]), limits=LIMITS).case("title: x")


JOURNEY = JourneyDraft(title="Decoding a response", destination="Trace it.", introduction="It decodes.", search_title="Decoding", search_description="Review one change.")


def test_a_journey_is_asked_again_with_every_problem_its_check_names():
    model = Scripted([JOURNEY.model_copy(update={"title": "Where credentials go"}), JOURNEY])

    def check(draft: JourneyDraft) -> tuple[str, ...]:
        if draft.title == JOURNEY.title:
            return ()
        return ("the title names credentials", "the copy counts four")

    assert ModelCopywriter(model=model, limits=LIMITS).journey("case 1 of 1", check) == JOURNEY
    assert model.requests[0].stage == "journey_copy"
    assert "<journey>\ncase 1 of 1\n</journey>" in model.requests[0].content
    assert "the title names credentials, and the copy counts four" in model.requests[1].tail


def test_a_journey_that_fails_its_check_twice_stops_the_copy():
    with pytest.raises(CopyRefused, match="the title names credentials"):
        ModelCopywriter(model=Scripted([JOURNEY, JOURNEY]), limits=LIMITS).journey("case 1 of 1", lambda _: ("the title names credentials",))
