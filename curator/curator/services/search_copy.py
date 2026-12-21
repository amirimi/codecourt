"""The search entry of one page a delivery adds, drafted by the model from the page's own material (docs/curator.md
section 13). An answer past the contract's limits is asked once more with the overrun named. A second overrun, a
refusal, a broken answer or the route's usage limit stops the copy with the reason, and the delivery with it."""

from __future__ import annotations

from dataclasses import dataclass

from curator.domain.search_copy import CopyKind, SearchEntry, SearchLimits, overrun
from curator.services.ports import CopyRefused, Model, ModelLimited, ModelOutputInvalid, ModelRefused, ModelRequest
from curator.services.rulebook import prompt

COPY_PROMPT = "search_copy"
COPY_TOKENS = 4_000
COPY_SECONDS = 120.0
ATTEMPTS = 2


def copy_content(kind: CopyKind, material: str, limits: SearchLimits) -> str:
    return "\n".join(
        [
            f"The page is a {kind}. The title runs at most {limits.title} characters and the description at most {limits.description} characters.",
            f"<{kind}>\n{material}\n</{kind}>",
        ]
    )


@dataclass(frozen=True)
class ModelCopywriter:
    model: Model
    limits: SearchLimits

    def request(self, kind: CopyKind, material: str, tail: str) -> ModelRequest:
        return ModelRequest(
            stage=COPY_PROMPT,
            system=prompt(COPY_PROMPT),
            content=copy_content(kind, material, self.limits),
            tail=tail,
            cached=False,
            block=COPY_PROMPT,
            max_tokens=COPY_TOKENS,
            seconds=COPY_SECONDS,
        )

    def asked(self, request: ModelRequest) -> SearchEntry:
        try:
            entry, _ = self.model.ask(request, SearchEntry)
        except (ModelRefused, ModelOutputInvalid, ModelLimited) as stopped:
            raise CopyRefused(str(stopped)) from stopped
        return entry

    def draft(self, kind: CopyKind, material: str) -> SearchEntry:
        tail = ""
        problem = None
        for _ in range(ATTEMPTS):
            entry = self.asked(self.request(kind, material, tail))
            problem = overrun(entry, self.limits)
            if problem is None:
                return entry
            tail = f"Your last answer broke a limit: {problem}. Answer again within the limits."
        raise CopyRefused(f"the {kind}'s search copy stayed past the contract's limits: {problem}")
