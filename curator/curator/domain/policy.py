"""`policy.yaml`: budgets, enabled families, publication modes, the model and its prices. Every value is a starting
value to measure, and none is a measured result. A mode changes only by a pull request to the file."""

from __future__ import annotations

import hashlib
from importlib.resources.abc import Traversable
from typing import Literal

import yaml

from curator.domain.contracts import Frozen, Use
from curator.domain.dependencies import Interpreter
from curator.domain.families import FamilyRegistry
from curator.domain.outcome import Abstain


Mode = Literal["shadow", "auto"]
SourceClass = Literal["repository_code", "discussion", "release_notes", "advisory", "other"]


class Price(Frozen):
    input_per_million: float
    output_per_million: float
    cache_read_per_million: float
    cache_write_per_million: float


class ModelPolicy(Frozen):
    id: str
    effort: Literal["low", "medium", "high"]
    base_url: str


class ClaudeCodeRoute(Frozen):
    """The model the Claude Code route names to the `claude` binary, the same model `model.id` names to OpenRouter."""

    model: str


class Routes(Frozen):
    """What each route beside OpenRouter needs. It sits apart from `model`, so choosing a route never changes a job
    key, and a reply recorded by one route answers the other."""

    claude_code: ClaudeCodeRoute


class RoutingPolicy(Frozen):
    """The providers OpenRouter tries first, in order, and whether it may fall back to another when they fail. It sits
    apart from `model` because it changes who serves a request, never what the request asks, so editing it leaves
    every recorded reply answering."""

    order: tuple[str, ...]
    allow_fallbacks: bool


class EpisodeBudget(Frozen):
    http_requests: int
    artifact_versions: int
    source_bytes: int
    body_bytes: int
    sandbox_cpu_seconds: int
    tests_sandbox_seconds: int
    probe_seconds: int
    probes: int
    model_requests: int
    input_tokens: int
    output_tokens: int
    active_seconds: int
    cost_usd: float


class FamilyPolicy(Frozen):
    enabled: bool
    auto_qualified: bool


class SandboxPolicy(Frozen):
    image: str
    memory: str
    cpus: str
    batch_seconds: int
    repeats: int


class SuiteSandboxPolicy(Frozen):
    """The second tier: the image, its interpreters with their release dates, and the limits of a test run."""

    image: str
    memory: str
    cpus: str
    test_seconds: int
    batch_seconds: int
    repeats: int
    cache_bytes: int
    interpreters: tuple[Interpreter, ...]


class LineagePolicy(Frozen):
    """Rulebook 4's caps on a repository's tables: revisions and inputs a table, tables a run, the sandbox time every
    table of one repository may spend together, and the links a trajectory's chain follows before it ends unknown."""

    revisions: int
    inputs: int
    functions: int
    sandbox_seconds: int
    chain: int


class DeliveryPolicy(Frozen):
    """Where `curator deliver` opens its pull request, and how many challenges one carries."""

    repository: str
    base: str
    remote: str
    challenges: int


class Policy(Frozen):
    rulebook: int
    model: ModelPolicy
    routing: RoutingPolicy
    routes: Routes
    prices: dict[str, Price]
    budget: EpisodeBudget
    families: dict[str, FamilyPolicy]
    modes: dict[str, dict[str, Mode]]
    document_hosts: tuple[str, ...]
    use: dict[SourceClass, Use]
    osi_licenses: tuple[str, ...]
    sandbox: SandboxPolicy
    tests_sandbox: SuiteSandboxPolicy
    lineage: LineagePolicy
    delivery: DeliveryPolicy
    auto_episodes_per_week: int

    def enabled(self, family: str) -> bool:
        entry = self.families.get(family)
        return entry is not None and entry.enabled

    def mode(self, profile: str, family: str) -> Mode:
        return self.modes.get(profile, {}).get(family, "shadow")

    def price(self) -> Price:
        price = self.prices.get(self.model.id)
        assert price is not None, f"policy.yaml has no price for {self.model.id}"
        return price


class PolicyError(ValueError):
    pass


def check_policy(policy: Policy, registry: FamilyRegistry) -> Policy:
    """Refuse a policy that names an unknown family or puts a profile in auto for a family not qualified for it."""
    for key in policy.families:
        if registry.get(key) is None:
            raise PolicyError(f"policy.yaml names the family {key}, which the registry does not hold.")
    for profile, modes in policy.modes.items():
        for family, mode in modes.items():
            entry = policy.families.get(family)
            if entry is None:
                raise PolicyError(f"policy.yaml sets a mode for {profile} and the unknown family {family}.")
            if mode == "auto" and not entry.auto_qualified:
                raise PolicyError(f"policy.yaml puts {profile} in auto for {family}, which is not qualified for auto.")
    if policy.model.id not in policy.prices:
        raise PolicyError(f"policy.yaml has no price for the model {policy.model.id}.")
    return policy


def load_policy(path: Traversable, registry: FamilyRegistry) -> Policy:
    return check_policy(Policy.model_validate(yaml.safe_load(path.read_text())), registry)


def model_policy_sha256(policy: Policy) -> str:
    """The hash of the only policy fields a model request reads, so editing a budget, a family or a mode leaves every
    recorded reply answering."""
    return hashlib.sha256(policy.model.model_dump_json().encode()).hexdigest()


def enablement(policy: Policy, family: str) -> Abstain | None:
    """A candidate of a family that `policy.yaml` does not enable stops before any work is done for it."""
    if policy.enabled(family):
        return None
    return Abstain(reason="family_not_enabled", stage="enablement", detail=f"policy.yaml does not enable {family}")
