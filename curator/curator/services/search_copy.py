"""The words a delivery adds, drafted by the model (docs/curator.md section 13): the search entry of a case, from the case,
and what a new journey says about itself, from the cases it holds. An answer that breaks a rule is asked once more with
the problem named. A second one, a refusal, a broken answer or the route's usage limit stops the copy with the reason,
and the delivery with it."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel

from curator.domain.journey_copy import JourneyDraft
from curator.domain.search_copy import SearchEntry, SearchLimits, overrun
from curator.services.ports import CopyRefused, Model, ModelLimited, ModelOutputInvalid, ModelRefused, ModelRequest
from curator.services.rulebook import prompt

CASE_PROMPT = "search_copy"
JOURNEY_PROMPT = "journey_copy"
COPY_TOKENS = 4_000
COPY_SECONDS = 120.0
ATTEMPTS = 2


@dataclass(frozen=True)
class ModelCopywriter:
    model: Model
    limits: SearchLimits

    def request(self, stage: str, page: str, material: str, tail: str) -> ModelRequest:
        limits = f"The search title runs at most {self.limits.title} characters and the search description at most {self.limits.description} characters."
        return ModelRequest(
            stage=stage,
            system=prompt(stage),
            content=f"{limits}\n<{page}>\n{material}\n</{page}>",
            tail=tail,
            cached=False,
            block=stage,
            max_tokens=COPY_TOKENS,
            seconds=COPY_SECONDS,
        )

    def asked[Draft: BaseModel](self, request: ModelRequest, output: type[Draft]) -> Draft:
        try:
            draft, _ = self.model.ask(request, output)
        except (ModelRefused, ModelOutputInvalid, ModelLimited) as stopped:
            raise CopyRefused(str(stopped)) from stopped
        return draft

    def accepted[Draft: BaseModel](self, stage: str, page: str, material: str, output: type[Draft], check: Callable[[Draft], tuple[str, ...]]) -> Draft:
        tail = ""
        problem = ""
        for _ in range(ATTEMPTS):
            draft = self.asked(self.request(stage, page, material, tail), output)
            found = check(draft)
            if not found:
                return draft
            problem = ", and ".join(found)
            tail = f"Your last answer broke a rule: {problem}. Answer again."
        raise CopyRefused(f"the {page}'s copy still broke a rule: {problem}")

    def within_limits(self, entry: SearchEntry) -> tuple[str, ...]:
        found = overrun(entry, self.limits)
        if found is None:
            return ()
        return (found,)

    def case(self, material: str) -> SearchEntry:
        return self.accepted(CASE_PROMPT, "case", material, SearchEntry, self.within_limits)

    def journey(self, material: str, check: Callable[[JourneyDraft], tuple[str, ...]]) -> JourneyDraft:
        return self.accepted(JOURNEY_PROMPT, "journey", material, JourneyDraft, check)
