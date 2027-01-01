"""The Worth judge: one request for each piece, answered from the page alone (docs/curator.md, "The Worth judge")."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from importlib.resources import files

import yaml

from curator.domain.gold import GoldPiece
from curator.domain.worth import Judged, WorthExample, WorthReply, worth_drop
from curator.services.ports import Model, ModelRequest
from curator.services.rulebook import template

STAGE = "worth"
REPLY_TOKENS = 4_000
REPLY_SECONDS = 300.0


def judge_file(name: str) -> dict[str, list[dict[str, object]]]:
    return yaml.safe_load(files("curator").joinpath("judges", f"{name}.yaml").read_text())


def worth_examples() -> tuple[WorthExample, ...]:
    return tuple(WorthExample.model_validate(example) for example in judge_file(STAGE)["examples"])


def worth_gold() -> tuple[GoldPiece, ...]:
    return tuple(GoldPiece.model_validate(piece) for piece in judge_file(f"{STAGE}-gold")["pieces"])


def example_block(example: WorthExample) -> str:
    reply = json.dumps(example.model_dump(include=set(WorthReply.model_fields) - {"schema_version"}), ensure_ascii=False, indent=2)
    return f"<example>\n<page>\n{example.shown}\n</page>\n<reply>\n{reply}\n</reply>\n</example>"


def worth_rules(examples: tuple[WorthExample, ...]) -> str:
    return "\n\n".join([template(STAGE).strip(), *(example_block(example) for example in examples)])


def page_source() -> str:
    """The code that lays out a page, which decides what the judge is shown."""
    return files("curator").joinpath("services", "pages.py").read_text()


@dataclass(frozen=True)
class WorthJudge:
    model: Model
    model_id: str
    rules: str
    page_source: str

    def version(self) -> str:
        """Changes with the prompt, the examples, the model or how a page is built, and each change has to be measured
        again."""
        return hashlib.sha256(json.dumps([self.model_id, self.rules, self.page_source]).encode()).hexdigest()[:12]

    def judge(self, key: str, page: str) -> Judged:
        request = ModelRequest(stage=STAGE, system=self.rules, content=f"<page>\n{page}\n</page>", tail="", cached=False, block=STAGE, max_tokens=REPLY_TOKENS, seconds=REPLY_SECONDS)
        reply, _ = self.model.ask(request, WorthReply)
        return Judged(key=key, judge=self.version(), reply=reply, dropped=worth_drop(reply, page))
