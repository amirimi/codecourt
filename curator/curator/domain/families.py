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

F1 = FamilySpec(
    key="F1",
    title="Merged, then corrected",
    central_claim_kinds=frozenset({"observation"}),
    evidence=("probes", "attribution"),
    cut_rule="introducing_change",
    skeleton="merged_then_corrected",
    option_roles=F1_F2_ROLES,
    requires=None,
    gates=F1_F2_GATES,
)
F2 = FamilySpec(
    key="F2",
    title="The correction",
    central_claim_kinds=frozenset({"observation"}),
    evidence=("probes", "attribution"),
    cut_rule="correcting_change",
    skeleton="the_correction",
    option_roles=F1_F2_ROLES,
    requires="F1",
    gates=(*F1_F2_GATES, "E9"),
)


class FamilyRegistry:
    """The families the curator knows, by key. Registering a family adds a record and changes no stage."""

    def __init__(self, families: tuple[FamilySpec, ...]) -> None:
        keys = [family.key for family in families]
        assert len(set(keys)) == len(keys), f"family keys repeat: {keys}"
        for family in families:
            assert family.requires is None or family.requires in keys, f"{family.key} requires an unknown family"
        self.families = {family.key: family for family in families}

    def get(self, key: str) -> FamilySpec | None:
        return self.families.get(key)

    def keys(self) -> tuple[str, ...]:
        return tuple(self.families)

    def with_family(self, family: FamilySpec) -> FamilyRegistry:
        return FamilyRegistry((*self.families.values(), family))

    def dependents(self, key: str) -> tuple[FamilySpec, ...]:
        return tuple(family for family in self.families.values() if family.requires == key)


REGISTRY = FamilyRegistry((F1, F2))
