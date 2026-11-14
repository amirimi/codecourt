"""The reference episode's inputs, shared by the recorder and the offline tests: the seed, the section 2 probe table on
`rebuild_auth`, and the runs whose git answers and sandbox batches the golden store holds."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from curator.adapters.http import ReplayHttp
from curator.adapters.sandbox import harness_sha256
from curator.adapters.store import FileStore
from curator.domain.attribution import Limits
from curator.domain.budget import Meter
from curator.domain.contracts import Attribution, Episode, Observation, Probe, Seed
from curator.domain.families import REGISTRY
from curator.domain.outcome import Abstain
from curator.domain.policy import Policy
from curator.domain.profile import Profile
from curator.services.assemble import Assembled, assemble
from curator.services.observe import PackageFiles, attribute, observe, probe_id
from curator.services.ports import GitObjects, Sandbox
from tests.evidence_support import HARNESS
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
)


def rebuild_auth_probe(old: str, new: str) -> Probe:
    args = ({"$ns": {"url": new, "headers": {"Authorization": "Basic secret"}}}, {"$ns": {"request": {"$ns": {"url": old}}}})
    return Probe(id=probe_id(REBUILD_AUTH, args, READ), tier="harness", target=REBUILD_AUTH, args=args, self_attrs={"trust_env": False}, read=READ, asserted=None, origin="generated", origin_ref=None, overlay=None)


TABLE_PROBES = tuple(rebuild_auth_probe(old, new) for (old, new), _ in TABLE)


@dataclass(frozen=True)
class Reference:
    episode: Episode | Abstain
    table: tuple[Observation, ...]
    controls: tuple[Observation, ...]
    rebuild_attribution: Attribution


def limits(policy: Policy) -> Limits:
    return Limits(commits=policy.budget.attribution_commits, months=policy.budget.attribution_months, repeats=policy.sandbox.repeats)


def discriminating_rows() -> tuple[Probe, ...]:
    """The table's rows on `rebuild_auth` whose value differs between the fix's base and head."""
    return tuple(probe for probe, (_, cells) in zip(TABLE_PROBES, TABLE, strict=True) if cells.split()[3] != cells.split()[4])


def run_reference(golden: Path, scratch: Path, git: GitObjects, sandbox: Sandbox, profile: Profile, policy: Policy) -> Reference:
    """Assembles the episode from the seed alone, observes the table, and attributes the table's discriminating rows."""
    store = FileStore(scratch / "store")
    shutil.copytree(golden, store.root)
    sources = sources_over(ReplayHttp(store), store, git, policy, profile)
    meter = Meter(limits=policy.budget, price=policy.price())
    assembled = assemble(SEED, tuple(REGISTRY.families.values()), store, sandbox, sources, git, profile, policy, meter, None)
    episode = assembled
    if isinstance(assembled, Assembled):
        assert not assembled.stopped, assembled.stopped
        episode = assembled.episode
    files = PackageFiles(git=git, roots=profile.package_roots)
    table = observe(TABLE_PROBES, TABLE_REVISIONS, sandbox, files)
    controls: tuple[Observation, ...] = ()
    if isinstance(episode, Episode):
        controls = observe(episode.probes, (INTRODUCING_HEAD,), sandbox, files)
    rebuild = attribute(discriminating_rows(), FIX_BASE, sandbox, files, git, sources, REPOSITORY, limits(policy))
    return Reference(episode=episode, table=table, controls=controls, rebuild_attribution=rebuild)


def harness() -> str:
    return harness_sha256(HARNESS)
