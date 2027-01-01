"""`policy.yaml`: budgets, enabled families, the model and its prices. Every value is a starting value to measure, and
none is a measured result. Every delivery is a shadow pull request the owner merges or closes."""

from __future__ import annotations

import hashlib
from datetime import date
from importlib.resources.abc import Traversable
from typing import Literal

import yaml
from inference.contracts import Effort
from pydantic import field_validator

from curator.domain.contracts import Frozen, Use
from curator.domain.dependencies import Interpreter, is_exact_pin
from curator.domain.families import FamilyRegistry
from curator.domain.outcome import Abstain


SourceClass = Literal["repository_code", "discussion", "release_notes", "advisory", "other"]


class Price(Frozen):
    input_per_million: float
    output_per_million: float
    cache_read_per_million: float
    cache_write_per_million: float


class ModelPolicy(Frozen):
    """The model every Claude reply is recorded under. The hash of this section is part of each job key, so it keeps
    the id and the address the first replies were recorded with. Nothing connects to `base_url`."""

    id: str
    effort: Effort
    base_url: str


class ClaudeCodeRoute(Frozen):
    """The name the `claude` binary knows the model of `model.id` by."""

    model: str


class Routes(Frozen):
    """What each subscription needs. It sits apart from `model`, so editing it leaves every recorded reply
    answering."""

    claude_code: ClaudeCodeRoute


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


class SandboxPolicy(Frozen):
    image: str
    memory: str
    cpus: str
    batch_seconds: int
    repeats: int


class SuiteSandboxPolicy(Frozen):
    """The second tier for Python: the image, its interpreters with their release dates, the packages provisioning may build from
    source, each at one exact version, and the limits of a test run."""

    image: str
    memory: str
    cpus: str
    test_seconds: int
    batch_seconds: int
    repeats: int
    cache_bytes: int
    source_builds: tuple[str, ...]
    interpreters: tuple[Interpreter, ...]

    @field_validator("source_builds")
    @classmethod
    def names_exact_versions(cls, builds: tuple[str, ...]) -> tuple[str, ...]:
        for build in builds:
            if not is_exact_pin(build):
                raise ValueError(f"the source build {build!r} is not one package at one exact version")
        return builds


class GoSandboxPolicy(Frozen):
    """The second tier for Go: the image, the one Go toolchain it runs every revision with, and the limits of a run.
    `compile_seconds` bounds compiling a batch's packages and `batch_seconds` running its tests. `cache_bytes` bounds the
    modules and what Go compiled, each on its own."""

    image: str
    go: str
    memory: str
    cpus: str
    test_seconds: int
    compile_seconds: int
    batch_seconds: int
    repeats: int
    cache_bytes: int


class LineagePolicy(Frozen):
    """Rulebook 4's caps on a repository's tables: revisions and inputs a table, the sandbox time every table of one
    repository may spend together, and the links a trajectory's chain follows before it ends unknown."""

    revisions: int
    inputs: int
    sandbox_seconds: int
    chain: int


class SearchPolicy(Frozen):
    """What one `curator search` may read from GitHub: its requests and the bytes it stores."""

    http_requests: int
    source_bytes: int


class ScanPolicy(Frozen):
    """What one `curator scan` may spend: the first day a pull request counts from, the earlier changes it tries for one
    fix, the revisions its search through a function's history runs, the tests it takes from one change, and its
    sandbox time. `enough` is how many bugs with an earlier change to show a repository needs before a second round."""

    since: date
    links: int
    revisions: int
    tests: int
    sandbox_seconds: int
    enough: int


class WorthPolicy(Frozen):
    """The bar the Worth judge has to meet before it decides anything: the share of good pieces it keeps, and of pieces
    with nothing to teach it drops."""

    keeps: float
    drops: float


class DeliveryPolicy(Frozen):
    """Where `curator deliver` opens its pull request, and how many challenges one carries."""

    repository: str
    base: str
    remote: str
    challenges: int


class Policy(Frozen):
    rulebook: int
    model: ModelPolicy
    routes: Routes
    prices: dict[str, Price]
    budget: EpisodeBudget
    families: dict[str, FamilyPolicy]
    document_hosts: tuple[str, ...]
    use: dict[SourceClass, Use]
    osi_licenses: tuple[str, ...]
    sandbox: SandboxPolicy
    tests_sandbox: SuiteSandboxPolicy
    go_sandbox: GoSandboxPolicy
    lineage: LineagePolicy
    search: SearchPolicy
    scan: ScanPolicy
    worth: WorthPolicy
    delivery: DeliveryPolicy

    def enabled(self, family: str) -> bool:
        entry = self.families.get(family)
        return entry is not None and entry.enabled

    def price(self) -> Price:
        price = self.prices.get(self.model.id)
        assert price is not None, f"policy.yaml has no price for {self.model.id}"
        return price


class PolicyError(ValueError):
    pass


def check_policy(policy: Policy, registry: FamilyRegistry) -> Policy:
    """Refuse a policy that names an unknown family or a model it has no price for."""
    for key in policy.families:
        if registry.get(key) is None:
            raise PolicyError(f"policy.yaml names the family {key}, which the registry does not hold.")
    if policy.model.id not in policy.prices:
        raise PolicyError(f"policy.yaml has no price for the model {policy.model.id}.")
    return policy


def load_policy(path: Traversable, registry: FamilyRegistry) -> Policy:
    return check_policy(Policy.model_validate(yaml.safe_load(path.read_text())), registry)


def model_policy_sha256(policy: Policy) -> str:
    """The hash of the only policy fields a model request reads, so editing a budget or a family leaves every
    recorded reply answering."""
    return hashlib.sha256(policy.model.model_dump_json().encode()).hexdigest()


def enablement(policy: Policy, family: str) -> Abstain | None:
    """A candidate of a family that `policy.yaml` does not enable stops before any work is done for it."""
    if policy.enabled(family):
        return None
    return Abstain(reason="family_not_enabled", stage="enablement", detail=f"policy.yaml does not enable {family}")
