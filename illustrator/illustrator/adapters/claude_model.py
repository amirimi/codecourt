"""The plan and the review on the owner's Claude subscription. The rulebook and instructions are the system prompt, and
structured output holds each reply to its schema. A reply already in the cache is never asked for again.

Claude Code checks a reply against its schema only once it is written. Asked for the plan as one nested object, the model
often left out that object's last brace, so it is asked for the plan's fields at the top level."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from inference.claude_code import claude_code_reply
from inference.contracts import Reply, RequestFailed, StructuredRequest
from pydantic import BaseModel

from illustrator.adapters.brackets import mended
from illustrator.adapters.cache import CachedReply, ResponseCache, digest
from illustrator.domain.budget import PLAN_MAX_TOKENS, REVIEW_MAX_TOKENS
from illustrator.domain.plan import FlatPlanAnswer, PlanAnswer
from illustrator.domain.policy import Policy
from illustrator.domain.protocols import PlanBrief, PlanReply, ReviewBrief, ReviewReply, Usage
from illustrator.domain.review import ReviewAnswers


Answer = TypeVar("Answer", bound=BaseModel)


def feedback_text(feedback: tuple[str, ...]) -> str:
    reasons = "\n".join(f"- {reason}" for reason in feedback)
    return (
        "<feedback>\nThe previous plan was refused for these reasons. Fix every one, and change nothing the reasons "
        f"do not touch.\n{reasons}\n</feedback>"
    )


def plan_parts(brief: PlanBrief) -> tuple[str, ...]:
    parts = (brief.case,)
    if brief.previous is not None:
        parts += (f"<previous_plan>\n{brief.previous}\n</previous_plan>",)
    if brief.feedback:
        parts += (feedback_text(brief.feedback),)
    return parts


def review_parts(brief: ReviewBrief) -> tuple[str, ...]:
    return brief.case, f"<plan>\n{brief.plan}\n</plan>"


def read_plan(raw: str) -> PlanAnswer:
    return FlatPlanAnswer.model_validate_json(raw).answer()


def reply_key(policy: Policy, system: str, parts: tuple[str, ...], output: type[BaseModel], max_tokens: int) -> str:
    """The parts are hashed as the content blocks they were first sent in, so replies cached then still answer."""
    content = json.dumps([{"type": "text", "text": part} for part in parts], sort_keys=True)
    return digest(policy.model.id, policy.model.effort, str(max_tokens), output.__name__, system, content)


@dataclass(frozen=True)
class ClaudeModel:
    """Both the planner and the reviewer. Each request is a process of its own, so the review never sees the plan's."""

    policy: Policy
    cache: ResponseCache
    clock: Callable[[], float]

    def plan(self, brief: PlanBrief, seconds: float) -> PlanReply:
        answer, usage = self.ask(brief.system, plan_parts(brief), PlanAnswer, FlatPlanAnswer, read_plan, PLAN_MAX_TOKENS, seconds)
        return PlanReply(answer=answer, usage=usage)

    def review(self, brief: ReviewBrief, seconds: float) -> ReviewReply:
        answers, usage = self.ask(brief.system, review_parts(brief), ReviewAnswers, ReviewAnswers, ReviewAnswers.model_validate_json, REVIEW_MAX_TOKENS, seconds)
        return ReviewReply(answers=answers, usage=usage)

    def ask(self, system: str, parts: tuple[str, ...], kept: type[Answer], asked: type[BaseModel], read: Callable[[str], Answer], max_tokens: int, seconds: float) -> tuple[Answer, Usage]:
        """The reply as `kept`, which names it in the cache. The model is asked for `asked`, and `read` turns one into
        the other."""
        key = reply_key(self.policy, system, parts, kept, max_tokens)
        cached = self.cache.get(key)
        if cached is not None:
            return kept.model_validate_json(cached.output), Usage(input_tokens=0, output_tokens=0, seconds=0.0)
        started = self.clock()
        request = StructuredRequest(system=system, prompt="\n\n".join(parts), max_tokens=max_tokens, seconds=seconds)
        reply = self.whole_reply(request, asked)
        answer = read(reply.raw)
        usage = Usage(input_tokens=reply.tokens.sent(), output_tokens=reply.tokens.output, seconds=self.clock() - started)
        self.cache.put(key, CachedReply(output=answer.model_dump_json(), input_tokens=usage.input_tokens, output_tokens=usage.output_tokens))
        return answer, usage

    def whole_reply(self, request: StructuredRequest, asked: type[BaseModel]) -> Reply:
        """The reply, with any closing bracket it lost put back."""
        try:
            return claude_code_reply(self.policy.routes.claude_code.model, self.policy.model.effort, request, asked)
        except RequestFailed as failed:
            if failed.raw is None or failed.tokens is None:
                raise
            whole = mended(failed.raw, asked)
            if whole is None:
                raise
            return Reply(raw=whole, tokens=failed.tokens)
