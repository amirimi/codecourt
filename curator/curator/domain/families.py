"""The family registry. A family is one record naming the evidence its central claim may rest on, the evidence
builders that run before any model request, how its cuts are chosen, its skeleton, its option roles and its gates.
The pipeline reads this registry and names no family in its own code. Builders, cut rules, skeletons and gates are
referenced by name and resolved through the services that hold them."""

from __future__ import annotations

from curator.domain.contracts import FamilySpec, OptionRole, Trajectory


LINEAGE_ROLES = (
    OptionRole(key="accept", response_claims=frozenset({"recorded_fact", "observation", "attributed_position"}), required=True),
    OptionRole(key="keep_existing", response_claims=frozenset({"observation", "attributed_position", "recorded_fact"}), required=True),
    OptionRole(key="accept_narrower", response_claims=frozenset({"recorded_fact", "observation", "attributed_position"}), required=False),
    OptionRole(key="request", response_claims=frozenset({"absence", "attributed_position", "recorded_fact", "observation"}), required=False),
)
FAILURE_WORDS = (
    "bug", "bugs", "buggy", "fix", "fixes", "fixed", "fixing", "leak", "leaks", "leaked", "leaking", "leakage",
    "vulnerable", "vulnerability", "vulnerabilities", "regress", "regressed", "regression", "regressions", "broke",
    "broken", "wrong", "wrongly", "unsafe", "flaw", "flaws", "flawed", "revert", "reverts", "reverted", "reverting",
    "cve", "cves",
)

LINEAGE = FamilySpec(
    key="lineage",
    title="A change one function's history later undid",
    seeds_from=frozenset({"fixed", "reverted"}),
    central_claim_kinds=frozenset({"observation"}),
    evidence=("table", "report"),
    cut_rule="introducing_change",
    consequence_rule="consequence",
    skeleton="merged_then_corrected",
    option_roles=LINEAGE_ROLES,
    gates=("E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8", "R1"),
    outcome_words=FAILURE_WORDS,
)

HELD = FamilySpec(
    key="held",
    title="A change one function's history kept",
    seeds_from=frozenset({"held"}),
    central_claim_kinds=frozenset({"observation"}),
    evidence=("held_table",),
    cut_rule="introducing_change",
    consequence_rule=None,
    skeleton="merged_then_held",
    option_roles=LINEAGE_ROLES,
    gates=("E1", "E2", "E3", "E5", "R1"),
    outcome_words=FAILURE_WORDS,
    lesson=(
        "No later change fixed, reverted or altered the behaviour this change began, and the newest change to the "
        "function still shows it. The payoff states what made the change safe to merge, drawn from the central claim, "
        "the behaviour that held."
    ),
)


class FamilyRegistry:
    """The families the curator knows, by key. Registering a family adds a record and changes no stage."""

    def __init__(self, families: tuple[FamilySpec, ...]) -> None:
        keys = [family.key for family in families]
        assert len(set(keys)) == len(keys), f"family keys repeat: {keys}"
        self.families = {family.key: family for family in families}

    def get(self, key: str) -> FamilySpec | None:
        return self.families.get(key)

    def keys(self) -> tuple[str, ...]:
        return tuple(self.families)

    def with_family(self, family: FamilySpec) -> FamilyRegistry:
        return FamilyRegistry((*self.families.values(), family))

    def seeded_by(self, trajectory: Trajectory) -> tuple[FamilySpec, ...]:
        """The families a change of this trajectory seeds."""
        return tuple(family for family in self.families.values() if trajectory in family.seeds_from)


REGISTRY = FamilyRegistry((LINEAGE, HELD))
