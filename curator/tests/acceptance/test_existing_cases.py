"""C1 against the hand-written Requests cases: each case's before and after files are compared with the upstream blobs
at the revisions its own `case.yaml` record names, recorded through `RecordingGit`. The `netrc-hostname-lookup` files
fold the file search into a function upstream never had, so they fail, and the other three cases pass."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from curator.adapters.git_objects import ReplayGit
from curator.adapters.codecourt_case import CAPACITY
from curator.adapters.codecourt_contract import Checkout
from curator.adapters.store import FileStore
from curator.domain.contracts import (
    ZERO_USAGE,
    ArtifactVersion,
    Composition,
    Episode,
    Evidence,
    Excerpt,
    ExcerptSide,
    Exhibit,
    JourneyPlan,
)
from curator.domain.evidence_text import blob_native_id, sha256_of
from curator.domain.families import LINEAGE
from curator.domain.gates.context import GateContext
from curator.domain.gates.registry import GATES
from tests.golden.blobs import (
    BLOBS_STORE,
    REPOSITORY,
    REQUESTS_CASES,
    case_record,
)

MOMENT = datetime(2026, 11, 13, tzinfo=UTC)


def blob_version(path: str, commit: str, text: str) -> ArtifactVersion:
    return ArtifactVersion.model_validate(
        {
            "id": f"av_{sha256_of(blob_native_id(path, commit))[:16]}",
            "provider": "git",
            "repository": REPOSITORY,
            "kind": "blob",
            "native_id": blob_native_id(path, commit),
            "version_key": commit,
            "url": f"https://github.com/{REPOSITORY}/blob/{commit}/{path}",
            "author": None,
            "agent": "none",
            "object_sha256": sha256_of(text),
            "text_sha256": None,
            "created_at": None,
            "edited_at": None,
            "fetched_at": MOMENT,
            "available_by": MOMENT,
            "availability_basis": "git_object_at_event",
            "availability_refs": (),
            "complete": True,
            "use": "excerpt",
            "license": "Apache-2.0",
        }
    )


def case_context(case: str, policy, codecourt: Checkout, limits) -> GateContext:
    cases = codecourt.fixtures() / "cases"
    document = case_record(cases, case)
    record = document["record"]
    git = ReplayGit(FileStore(BLOBS_STORE), REPOSITORY)
    versions, excerpts, texts = [], [], {}
    for index, entry in enumerate(document["files"]):
        sides = []
        for commit, local in ((record["base"], entry["before"]), (record["reviewed"], entry["after"])):
            data = git.blob(commit, entry["path"])
            assert data is not None
            upstream = data.decode()
            version = blob_version(entry["path"], commit, upstream)
            shown = (cases / case / local).read_text()
            versions.append(version)
            texts[version.object_sha256] = upstream
            texts[sha256_of(shown)] = shown
            sides.append(ExcerptSide(revision=commit, blob_version=version.id, kept=(), sha256=sha256_of(shown)))
        excerpts.append(Excerpt(id=f"ex_{index}", kind="change", path=entry["path"], name=local, view=None, before=sides[0], after=sides[1], members=(), left_out=()))
    episode = Episode(id="ep", profile="psf-requests", seed=case, versions=tuple(versions), relationships=(), events=(), probes=(), observations=(), discriminating=(), attribution=None, cuts=(), outcomes=(), horizon=date(2026, 11, 13))
    plan = JourneyPlan(
        id=f"plan_{case}",
        family=LINEAGE.key,
        episode="ep",
        cuts=(),
        exhibits=tuple(Exhibit(id=f"x_{excerpt.id}", kind="code", ref=excerpt.id, disclose="entry", available_by=MOMENT) for excerpt in excerpts),
        quotes=(),
        beats=(),
        decisions=(),
        central_claim="none",
        payoff=(),
        target="codecourt_case",
    )
    return GateContext(
        composition=Composition(plan=plan, findings=(), manifests=(), usage=ZERO_USAGE, attempts=1),
        evidence=Evidence(episode=episode, excerpts=tuple(excerpts), excerpt_observations=(), claims=(), texts=texts),
        family=LINEAGE,
        policy=policy,
        capacity=CAPACITY,
        limits=limits,
        catalogue=(),
        passed_cuts=frozenset(),
    )


@pytest.mark.parametrize("case", REQUESTS_CASES)
def test_only_the_netrc_case_fails_c1_against_its_recorded_upstream_blobs(case, policy, codecourt, limits):
    result = GATES["C1"](case_context(case, policy, codecourt, limits))
    if case == "netrc-hostname-lookup":
        assert not result.passed
        assert "utils.py" in result.detail
    else:
        assert result.passed, result.detail
