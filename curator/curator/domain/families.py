"""The family registry. A family is one record naming the evidence its central claim may rest on, the evidence
builders that run before any model request, how its cuts are chosen, its skeleton, its option roles and its gates.
The pipeline reads this registry and names no family in its own code. Builders, cut rules, skeletons and gates are
referenced by name and resolved through `curator.services.registry`."""

from __future__ import annotations

from curator.domain.contracts import FamilySpec, OptionRole


F1_F2_ROLES = (
    OptionRole(key="accept", response_claims=frozenset({"recorded_fact", "observation", "attributed_position"})),
    OptionRole(key="accept_narrower", response_claims=frozenset({"recorded_fact"})),
    OptionRole(key="keep_existing", response_claims=frozenset({"observation", "attributed_position", "recorded_fact"})),
    OptionRole(key="defer", response_claims=frozenset({"absence", "recorded_fact"})),
)
F1_F2_GATES = ("E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8")
FAILURE_WORDS = (
    "bug", "bugs", "buggy", "fix", "fixes", "fixed", "fixing", "leak", "leaks", "leaked", "leaking", "leakage",
    "vulnerable", "vulnerability", "vulnerabilities", "regress", "regressed", "regression", "regressions", "broke",
    "broken", "wrong", "wrongly", "unsafe", "flaw", "flaws", "flawed", "revert", "reverts", "reverted", "reverting",
    "cve", "cves",
)
OUTCOME_WORDS = ("merged", "landed", "released", "shipped", "reverted", "reverting")

F1 = FamilySpec(
    key="F1",
    title="Merged, then corrected",
    central_claim_kinds=frozenset({"observation"}),
    evidence=("probes", "report", "attribution"),
    cut_rule="introducing_change",
    skeleton="merged_then_corrected",
    option_roles=F1_F2_ROLES,
    requires=None,
    gates=F1_F2_GATES,
    outcome_words=FAILURE_WORDS,
    failure_shown=False,
    fallback=None,
    fallback_reasons=(),
)
F2 = FamilySpec(
    key="F2",
    title="The correction",
    central_claim_kinds=frozenset({"observation"}),
    evidence=("probes", "report", "attribution"),
    cut_rule="correcting_change",
    skeleton="the_correction",
    option_roles=F1_F2_ROLES,
    requires="F1",
    gates=(*F1_F2_GATES, "E9"),
    outcome_words=OUTCOME_WORDS,
    failure_shown=True,
    fallback="F3",
    fallback_reasons=("E9", "review_refused_twice"),
)
F3 = FamilySpec(
    key="F3",
    title="The repair",
    central_claim_kinds=frozenset({"observation"}),
    evidence=("probes", "report"),
    cut_rule="correction_alone",
    skeleton="the_repair",
    option_roles=F1_F2_ROLES,
    requires=None,
    gates=("E1", "E2", "E5", "E6", "E7", "E8", "E10"),
    outcome_words=OUTCOME_WORDS,
    failure_shown=True,
    fallback=None,
    fallback_reasons=(),
)


class FamilyRegistry:
    """The families the curator knows, by key. Registering a family adds a record and changes no stage."""

    def __init__(self, families: tuple[FamilySpec, ...]) -> None:
        keys = [family.key for family in families]
        assert len(set(keys)) == len(keys), f"family keys repeat: {keys}"
        for family in families:
            assert family.requires is None or family.requires in keys, f"{family.key} requires an unknown family"
            assert family.fallback is None or family.fallback in keys, f"{family.key} falls back to an unknown family"
        self.families = {family.key: family for family in families}

    def get(self, key: str) -> FamilySpec | None:
        return self.families.get(key)

    def keys(self) -> tuple[str, ...]:
        return tuple(self.families)

    def with_family(self, family: FamilySpec) -> FamilyRegistry:
        return FamilyRegistry((*self.families.values(), family))

    def dependents(self, key: str) -> tuple[FamilySpec, ...]:
        return tuple(family for family in self.families.values() if family.requires == key)

    def fallbacks(self) -> frozenset[str]:
        """The families built only when another stops."""
        return frozenset(family.fallback for family in self.families.values() if family.fallback is not None)


REGISTRY = FamilyRegistry((F1, F2, F3))
