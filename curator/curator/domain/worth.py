"""What the Worth judge learns from, answers and is measured by (docs/curator.md, "The Worth judge")."""

from __future__ import annotations

import re
from typing import Literal, assert_never

from pydantic import Field

from curator.domain.contracts import Frozen

WorthAnswer = Literal["take", "leave", "unsure"]
ModelDrop = Literal["not_worth_it", "unsure", "quote_missing"]
MODEL_DROPS: tuple[ModelDrop, ...] = ("not_worth_it", "unsure", "quote_missing")
LINE_MARK = re.compile(r"^[+-]", re.MULTILINE)


class WorthReply(Frozen):
    """The judge's reply, in the order it is written: the evidence first and the answer last."""

    quotes: tuple[str, ...] = Field(min_length=1, max_length=3)
    call: str
    deciding_fact: str
    lesson: str
    reason: str
    answer: WorthAnswer

    def complete(self) -> bool:
        return all(part.strip() for part in (self.call, self.deciding_fact, self.lesson))


class WorthExample(WorthReply):
    """One real piece with the part of its page that matters and the answer it should get."""

    repository: str
    piece: str
    shown: str


class Judged(Frozen):
    """One piece after the judge, under the judge's version. `dropped` is None when the piece is taken."""

    key: str
    judge: str
    reply: WorthReply
    dropped: ModelDrop | None


def squeezed(text: str) -> str:
    """The text without diff marks or differences in spacing, which a copied passage often loses."""
    return " ".join(LINE_MARK.sub("", text).split())


def quotes_found(quotes: tuple[str, ...], shown: str) -> bool:
    held = squeezed(shown)
    return all(squeezed(quote) and squeezed(quote) in held for quote in quotes)


def worth_drop(reply: WorthReply, shown: str) -> ModelDrop | None:
    """Why a reply drops its piece. A piece is taken only on evidence that is on the page, with every part written."""
    if not quotes_found(reply.quotes, shown):
        return "quote_missing"
    match reply.answer:
        case "take":
            if reply.complete():
                return None
            return "unsure"
        case "leave":
            return "not_worth_it"
        case "unsure":
            return "unsure"
        case _:
            assert_never(reply.answer)
