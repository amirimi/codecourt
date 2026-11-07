"""The plan and the review on Claude Sonnet 5.5 through OpenRouter's Anthropic Messages endpoint, streamed so the time
guardian can stop a stage that runs long or falls silent. The rulebook and instructions sit in a cached system prefix,
and structured output holds each reply to its schema. OpenRouter takes no server-side fallback, so a declined request
ends the case."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

import anthropic
from anthropic.types.beta.parsed_beta_message import ParsedBetaMessage
from pydantic import BaseModel, ValidationError

from illustrator.adapters.cache import CachedReply, ResponseCache, digest
from illustrator.domain.budget import PLAN_MAX_TOKENS, REVIEW_MAX_TOKENS, SILENCE_SECONDS
from illustrator.domain.errors import ModelOutputInvalid, ModelRefused, ModelSilent, ModelTimedOut
from illustrator.domain.plan import PlanAnswer
from illustrator.domain.protocols import PlanBrief, PlanReply, ReviewBrief, ReviewReply, Usage
from illustrator.domain.review import ReviewAnswers


BASE_URL = "https://openrouter.ai/api"
MODEL = "anthropic/claude-sonnet-5.5"
EFFORT = "medium"
CONNECT_SECONDS = 5.0
TRANSIENT_STATUS = 500

Answer = TypeVar("Answer", bound=BaseModel)


def openrouter_client(key: str) -> anthropic.Anthropic:
    """A client that authenticates with the OpenRouter key alone, so no Anthropic key in the shell is ever sent."""
    return anthropic.Anthropic(base_url=BASE_URL, auth_token=key, api_key=None)


def feedback_text(feedback: tuple[str, ...]) -> str:
    reasons = "\n".join(f"- {reason}" for reason in feedback)
    return (
        "<feedback>\nThe previous plan was refused for these reasons. Fix every one, and change nothing the reasons "
        f"do not touch.\n{reasons}\n</feedback>"
    )


def plan_content(brief: PlanBrief) -> list[dict[str, str]]:
    content = [{"type": "text", "text": brief.case}]
    if brief.previous is not None:
        content.append({"type": "text", "text": f"<previous_plan>\n{brief.previous}\n</previous_plan>"})
    if brief.feedback:
        content.append({"type": "text", "text": feedback_text(brief.feedback)})
    return content


def review_content(brief: ReviewBrief) -> list[dict[str, str]]:
    return [{"type": "text", "text": brief.case}, {"type": "text", "text": f"<plan>\n{brief.plan}\n</plan>"}]


@dataclass(frozen=True)
class Streamer:
    client: anthropic.Anthropic
    cache: ResponseCache
    clock: Callable[[], float]

    def ask(self, system: str, content: list[dict[str, str]], output: type[Answer], max_tokens: int, seconds: float) -> tuple[Answer, Usage]:
        key = digest(MODEL, EFFORT, str(max_tokens), output.__name__, system, json.dumps(content, sort_keys=True))
        cached = self.cache.get(key)
        if cached is not None:
            return output.model_validate_json(cached.output), Usage(input_tokens=0, output_tokens=0, seconds=0.0)
        started = self.clock()
        answer, input_tokens, output_tokens = self.stream(system, content, output, max_tokens, seconds, started)
        self.cache.put(key, CachedReply(output=answer.model_dump_json(), input_tokens=input_tokens, output_tokens=output_tokens))
        return answer, Usage(input_tokens=input_tokens, output_tokens=output_tokens, seconds=self.clock() - started)

    def stream(self, system: str, content: list[dict[str, str]], output: type[Answer], max_tokens: int, seconds: float, started: float) -> tuple[Answer, int, int]:
        timeout = anthropic.Timeout(seconds, read=SILENCE_SECONDS, connect=CONNECT_SECONDS)
        try:
            with self.client.with_options(timeout=timeout, max_retries=0).beta.messages.stream(
                model=MODEL,
                max_tokens=max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": content}],
                output_config={"effort": EFFORT},
                output_format=output,
            ) as stream:
                for _event in stream:
                    if self.clock() - started > seconds:
                        raise ModelTimedOut(f"the stage passed its {seconds:.0f} seconds")
                message = stream.get_final_message()
        except anthropic.APITimeoutError as silent:
            raise ModelSilent(f"the stream sent nothing for {SILENCE_SECONDS:.0f} seconds") from silent
        except anthropic.APIConnectionError as lost:
            raise ModelOutputInvalid(f"the connection failed: {lost}") from lost
        except anthropic.APIStatusError as error:
            if error.status_code == 429 or error.status_code >= TRANSIENT_STATUS:
                raise ModelOutputInvalid(f"the API answered {error.status_code}") from error
            raise
        except ValidationError as invalid:
            raise ModelOutputInvalid(f"the reply broke its schema: {invalid.errors()[0]['msg']}") from invalid
        return self.answer_of(message, output), message.usage.input_tokens, message.usage.output_tokens

    def answer_of(self, message: ParsedBetaMessage[Answer], output: type[Answer]) -> Answer:
        if message.stop_reason == "refusal":
            category = None
            if message.stop_details is not None:
                category = message.stop_details.category
            raise ModelRefused(f"declined in the {category or 'unnamed'} category")
        if message.stop_reason == "max_tokens":
            raise ModelOutputInvalid("the reply ran out of tokens before it was complete")
        parsed = message.parsed_output
        if parsed is None:
            raise ModelOutputInvalid(f"the reply held no {output.__name__}")
        return parsed


@dataclass(frozen=True)
class AnthropicPlanner:
    streamer: Streamer

    def plan(self, brief: PlanBrief, seconds: float) -> PlanReply:
        answer, usage = self.streamer.ask(brief.system, plan_content(brief), PlanAnswer, PLAN_MAX_TOKENS, seconds)
        return PlanReply(answer=answer, usage=usage)


@dataclass(frozen=True)
class AnthropicReviewer:
    streamer: Streamer

    def review(self, brief: ReviewBrief, seconds: float) -> ReviewReply:
        answer, usage = self.streamer.ask(brief.system, review_content(brief), ReviewAnswers, REVIEW_MAX_TOKENS, seconds)
        return ReviewReply(answers=answer, usage=usage)
