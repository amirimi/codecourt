"""The reference episode's inputs, shared by the recorder and the offline tests: the seed and its finding from the
`should_strip_auth` table, the probe table on `rebuild_auth` in section 2 of docs/curator-history.md, and the runs
whose git answers and sandbox batches the golden store holds."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from curator.adapters.git_objects import ReplayGit
from curator.adapters.http import ReplayHttp
from curator.adapters.codecourt_contract import Checkout
from curator.adapters.sandbox import harness_sha256
from curator.commands.wiring import standalone_table_builder
from curator.adapters.store import FileStore
from curator.domain.budget import Meter, no_time
from curator.domain.consequence import Consequence, Finding, trajectories
from curator.domain.contracts import Episode, Observation, Probe, Seed
from curator.domain.families import REGISTRY
from curator.domain.lineage import FunctionChange, Lineage
from curator.domain.outcome import Abstain
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.services.assemble import Assembled, assemble
from curator.services.observe import PackageFiles, observe, probe_id
from curator.services.ports import GitObjects, Sandbox
from tests.conftest import GOLDEN
from tests.sources_support import sources_over


REPOSITORY = "psf/requests"
RUN_ID = "evidence-2026-11-13"
FIX_BASE = "7c812e919b3cd3267c2159be96ad63fff3dd1260"
FIX_HEAD = "ea9436a5d6a5934a906e91202349aabf9af75d15"
INTRODUCING_HEAD = "857e9b7ac20c3accf4cc328f594aecb8b6a644a6"
TABLE_REVISIONS = (
    "dd754d13de250a6af8a68a6a83a8b4419fd429c6",
    "3fbdd888a6406108edcf0633637dac8cbff757bc",
    INTRODUCING_HEAD,
    FIX_BASE,
    FIX_HEAD,
)
REBUILD_AUTH = "requests/sessions.py::SessionRedirectMixin.rebuild_auth"
READ = "'Authorization' in args[0].headers"
TABLE = (
    (("https://example.com/a", "https://other.org/b"), "strip strip strip strip strip"),
    (("https://example.com/a", "http://example.com/b"), "keep strip strip strip strip"),
    (("http://example.com/a", "https://example.com/b"), "keep strip keep keep keep"),
    (("http://example.com:80/a", "https://example.com:443/b"), "keep strip keep keep keep"),
    (("https://example.com:443/a", "https://example.com/b"), "keep strip strip strip keep"),
    (("http://example.com/a", "http://example.com:80/b"), "keep strip strip strip keep"),
    (("https://example.com:8443/a", "https://example.com/b"), "keep strip strip strip strip"),
    (("http://example.com:443/a", "http://example.com/b"), "keep strip strip strip strip"),
    (("https://example.com/a", "https://example.com/b"), "keep keep keep keep keep"),
)
SEED = Seed(
    id="seed_psf-requests_4851",
    profile="psf-requests",
    pull=4851,
    title="proper handling for default ports in auth stripping",
    merged_at=datetime(2018, 10, 29, 12, 48, 37, tzinfo=UTC),
    priority=1.0,
    state="new",
    reason=None,
    function="src/requests/sessions.py::SessionRedirectMixin.should_strip_auth",
    cut=INTRODUCING_HEAD,
    consequence=FIX_HEAD,
)
LINEAGE_REFERENCE = GOLDEN / "lineage-should-strip-auth"


def rebuild_auth_probe(old: str, new: str) -> Probe:
    args = ({"$ns": {"url": new, "headers": {"Authorization": "Basic secret"}}}, {"$ns": {"request": {"$ns": {"url": old}}}})
    return Probe(id=probe_id(REBUILD_AUTH, args, READ), tier="harness", target=REBUILD_AUTH, args=args, self_attrs={"trust_env": False}, read=READ, asserted=None, origin="generated", origin_ref=None, overlay=None)


TABLE_PROBES = tuple(rebuild_auth_probe(old, new) for (old, new), _ in TABLE)


@dataclass(frozen=True)
class Reference:
    episode: Episode | Abstain
    table: tuple[Observation, ...]
    controls: tuple[Observation, ...]


def reference_lineage() -> Lineage:
    document = json.loads((LINEAGE_REFERENCE / "lineage.json").read_text())
    changes = tuple(FunctionChange(**{**change, "committed_at": datetime.fromisoformat(change["committed_at"])}) for change in document["changes"])
    return Lineage(path=document["path"], member=document["member"], changes=changes)


def reference_finding(policy: Policy, profile: Profile, codecourt: Checkout) -> Finding:
    """The `should_strip_auth` table replayed from its golden store, and 4718's behaviour change with 4851 as its
    consequence."""
    from_store = FileStore(LINEAGE_REFERENCE / "store")
    builder = standalone_table_builder(from_store, policy, profile, ReplayGit(from_store, profile.repository), True, "replay", codecourt.harness())
    lineage = reference_lineage()
    table = builder.build(lineage, profile.window.since)
    found = next(item for item in trajectories(table, lineage, policy.lineage.chain, None) if isinstance(item, Consequence))
    return Finding(lineage=lineage, table=table, change=found)


def run_reference(golden: Path, scratch: Path, git: GitObjects, sandbox: Sandbox, profile: Profile, policy: Policy, codecourt: Checkout) -> Reference:
    """Assembles the episode from the seed alone, observes the table, and attributes the table's discriminating rows."""
    store = FileStore(scratch / "store")
    shutil.copytree(golden, store.root)
    sources = sources_over(ReplayHttp(store), store, git, policy, profile)
    meter = Meter(limits=policy.budget, price=policy.price(), stopwatch=no_time)
    assembled = assemble(SEED, reference_finding(policy, profile, codecourt), REGISTRY.seeded_by("fixed"), store, sandbox, sources, git, profile, policy, meter, None)
    episode = assembled
    if isinstance(assembled, Assembled):
        assert not assembled.stopped, assembled.stopped
        episode = assembled.episode
    files = PackageFiles(git=git, roots=profile.package_roots)
    table = observe(TABLE_PROBES, TABLE_REVISIONS, sandbox, files)
    controls: tuple[Observation, ...] = ()
    if isinstance(episode, Episode):
        controls = observe(episode.probes, (INTRODUCING_HEAD,), sandbox, files)
    return Reference(episode=episode, table=table, controls=controls)


def harness(codecourt: Checkout) -> str:
    return harness_sha256(codecourt.harness())
