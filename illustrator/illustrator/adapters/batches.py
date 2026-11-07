"""Plans and reviews through the Batches API, at half the standard rate. The requests match the streamed ones, with
the same model, effort, cached prefix and schema. The Batches API takes no fallbacks, so a declined request comes
back as a problem and the case is dropped."""

from __future__ import annotations

from dataclasses import dataclass

import anthropic
from pydantic import BaseModel

from illustrator.adapters.anthropic_model import EFFORT, MODEL, plan_content, review_content
from illustrator.domain.budget import PLAN_MAX_TOKENS, REVIEW_MAX_TOKENS
from illustrator.domain.plan import PlanAnswer
from illustrator.domain.review import ReviewAnswers
from illustrator.services.ports import BatchItem, BatchResult


def request_params(system: str, content: list[dict[str, str]], output: type[BaseModel], max_tokens: int) -> dict[str, object]:
    return {
        "model": MODEL,
        "max_tokens": max_tokens,
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": content}],
        "output_config": {"effort": EFFORT, "format": {"type": "json_schema", "schema": anthropic.transform_schema(output)}},
    }


def params_for(item: BatchItem) -> dict[str, object]:
    if item.review is not None:
        return request_params(item.review.system, review_content(item.review), ReviewAnswers, REVIEW_MAX_TOKENS)
    if item.plan is not None:
        return request_params(item.plan.system, plan_content(item.plan), PlanAnswer, PLAN_MAX_TOKENS)
    raise ValueError(f"The batch item {item.custom_id} carries neither a plan nor a review brief.")


def message_result(message: anthropic.types.Message) -> BatchResult:
    used = {"input_tokens": message.usage.input_tokens, "output_tokens": message.usage.output_tokens}
    if message.stop_reason == "refusal":
        return BatchResult(text=None, problem="the model declined it", **used)
    if message.stop_reason == "max_tokens":
        return BatchResult(text=None, problem="the reply ran out of tokens before it was complete", **used)
    text = next((block.text for block in message.content if block.type == "text"), None)
    if text is None:
        return BatchResult(text=None, problem="the reply held no text", **used)
    return BatchResult(text=text, problem=None, **used)


@dataclass(frozen=True)
class AnthropicBatcher:
    client: anthropic.Anthropic

    def submit(self, items: tuple[BatchItem, ...]) -> str:
        batch = self.client.messages.batches.create(requests=[{"custom_id": item.custom_id, "params": params_for(item)} for item in items])
        return batch.id

    def collect(self, batch: str) -> dict[str, BatchResult] | None:
        """Every request's result once the batch has ended, or None while it still runs."""
        if self.client.messages.batches.retrieve(batch).processing_status != "ended":
            return None
        results: dict[str, BatchResult] = {}
        for entry in self.client.messages.batches.results(batch):
            match entry.result.type:
                case "succeeded":
                    results[entry.custom_id] = message_result(entry.result.message)
                case other:
                    results[entry.custom_id] = BatchResult(text=None, problem=f"the request {other}", input_tokens=0, output_tokens=0)
        return results
