"""Rulebook 4's reference table: `should_strip_auth` in Requests, replayed from the store with no network, no Docker
and no model. Pull request 4718 created it and pull request 4851 changed four of its inputs again."""

import json
from datetime import datetime

from curator.adapters.git_objects import ReplayGit
from curator.adapters.store import FileStore
from curator.commands.wiring import policy_and_profile, standalone_table_builder
from curator.domain.consequence import Consequence, Held, trajectories
from curator.adapters.codecourt_contract import Checkout
from curator.domain.lineage import FunctionChange, Lineage
from tests.conftest import GOLDEN


REFERENCE = GOLDEN / "lineage-should-strip-auth"
CREATED = "857e9b7a"
CORRECTED = "ea9436a5"
TRUSTED_DOMAINS = "fbe48fbb"


def reference_lineage() -> Lineage:
    document = json.loads((REFERENCE / "lineage.json").read_text())
    changes = tuple(FunctionChange(**{**change, "committed_at": datetime.fromisoformat(change["committed_at"])}) for change in document["changes"])
    return Lineage(path=document["path"], member=document["member"], changes=changes)


def reference_table(codecourt: Checkout):
    policy, profile = policy_and_profile("psf-requests")
    store = FileStore(REFERENCE / "store")
    builder = standalone_table_builder(store, policy, profile, ReplayGit(store, profile.repository), True, "replay", codecourt.harness())
    return builder.build(reference_lineage(), profile.window.since)


def revision(table, prefix: str) -> str:
    return next(found for found in table.revisions if found.startswith(prefix))


def test_twelve_inputs_flip_where_4718_created_the_function_and_four_flip_again_at_4851(codecourt):
    table = reference_table(codecourt)
    assert len(table.rows) == 12
    assert len(table.revisions) == 6
    assert len(table.flips_at(revision(table, CREATED))) == 12
    assert len(table.flips_at(revision(table, CORRECTED))) == 4


def test_the_trusted_domains_cell_that_raised_in_the_harness_is_unobserved_and_makes_no_flip(codecourt):
    table = reference_table(codecourt)
    trusted = revision(table, TRUSTED_DOMAINS)
    assert any(table.cell(row.key, trusted) is None for row in table.rows)
    assert table.flips_at(trusted) == ()


def test_4718_is_fixed_by_4851_and_the_chain_ends_held(codecourt):
    policy, _ = policy_and_profile("psf-requests")
    table = reference_table(codecourt)
    found = trajectories(table, reference_lineage(), policy.lineage.chain, None)
    first = next(item for item in found if item.cut.startswith(CREATED))
    assert isinstance(first, Consequence)
    assert first.consequence.startswith(CORRECTED) and first.kind == "fixed"
    assert len(first.rows) == 4
    assert [link.sha[:8] for link in first.chain] == [CORRECTED]
    corrected = next(item for item in found if item.cut.startswith(CORRECTED))
    assert isinstance(corrected, Held)
    assert first.end == corrected.kind
