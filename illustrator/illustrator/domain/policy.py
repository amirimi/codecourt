"""Which model plans and reviews, as `policy.yaml` states it."""

from __future__ import annotations

from inference.contracts import Effort

from illustrator.domain.frozen import Frozen


class ModelPolicy(Frozen):
    id: str
    effort: Effort


class ClaudeCodeRoute(Frozen):
    model: str


class Routes(Frozen):
    claude_code: ClaudeCodeRoute


class Policy(Frozen):
    """`model` names cached replies, and `routes` names the model each subscription is asked for."""

    model: ModelPolicy
    routes: Routes
