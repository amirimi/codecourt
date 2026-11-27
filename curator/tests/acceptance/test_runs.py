"""Runs leave a record: a replayed build writes a manifest that `curator status` prints with every candidate's reason,
and `curator replay <run>` rebuilds the case it wrote byte for byte."""

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

import pytest

from curator.adapters.store import FileStore
from curator.cli import LICODE_ENVIRONMENT, main
from curator.domain.runs import RunManifest
from curator.services.reference import REFERENCE, reference_tree
from tests.acceptance.test_reference_build import FROZEN

HASH_LENGTH = 64


@dataclass(frozen=True)
class Recorded:
    store: FileStore
    manifest: RunManifest
    licode: Path


@pytest.fixture(scope="module")
def recorded(tmp_path_factory, licode, licode_python) -> Recorded:
    """The frozen store, sharing the suite's LiCode environment so the build makes no second one."""
    root = tmp_path_factory.mktemp("runs")
    store = FileStore(root / "store")
    shutil.copytree(FROZEN, store.root)
    (store.root / LICODE_ENVIRONMENT).symlink_to(licode_python.parent.parent, target_is_directory=True)
    tree = reference_tree(licode.fixtures(), root / "fixtures")
    code = main(["--store", str(store.root), "build", REFERENCE.profile, REFERENCE.function, "--tree", str(tree), "--licode", str(licode.root)])
    assert code == 0
    (manifest,) = store.manifests()
    return Recorded(store=store, manifest=manifest, licode=licode.root)


def test_the_build_leaves_a_manifest_naming_what_it_ran_on_and_every_candidate_s_reason(recorded):
    manifest = recorded.manifest
    assert (manifest.command, manifest.mode, manifest.profile, manifest.functions) == ("build", "replay", REFERENCE.profile, (REFERENCE.function,))
    assert manifest.clock == recorded.store.recorded_until()
    assert len(manifest.policy_sha256) == len(manifest.prompts_sha256) == HASH_LENGTH
    assert manifest.cap_usd == 3.0 and manifest.spent_usd > 0
    assert [(candidate.subject[:8], candidate.outcome) for candidate in manifest.candidates] == [("857e9b7a", "fixed"), ("ea9436a5", "held"), ("ea9436a5", "held")]
    assert manifest.candidates[-1].reason == "no review, comment or rewritten assertion carries a judgement to test"
    assert [(journey.family, journey.outcome) for journey in manifest.journeys] == [("lineage", "written")]
    assert [case.key for case in manifest.cases] == ["requests-4718-strip-authorization-header-whenever-root-url-changes"]


def test_status_prints_the_run_with_each_candidate_s_reason(recorded, capsys):
    assert main(["--store", str(recorded.store.root), "status", recorded.manifest.id]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith(f"{recorded.manifest.id}\tbuild\treplay")
    assert "857e9b7a\tfixed\tfixed by ea9436a5, ends held" in printed
    assert "ea9436a5\theld\tno review, comment or rewritten assertion carries a judgement to test" in printed
    assert "lineage\twritten\tevery gate passed" in printed


def test_legacy_run_preserves_spend_and_candidates_with_unrecorded_requests(recorded, tmp_path, capsys):
    store = FileStore(tmp_path)
    current = recorded.manifest
    assert current.requests == ()
    store.write_manifest(current)
    data = current.model_dump(mode="json")
    data["id"] = "legacy"
    del data["requests"]
    path = store.manifest_path("legacy")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(data))

    legacy = store.manifest("legacy")
    assert legacy is not None and legacy.requests is None
    assert legacy.spent_usd == current.spent_usd and legacy.candidates == current.candidates
    assert store.manifest(current.id) == current
    assert set(manifest.id for manifest in store.manifests()) == {current.id, "legacy"}
    assert main(["--store", str(tmp_path), "status"]) == 0
    assert capsys.readouterr().out.count("model request history: unrecorded") == 1


def test_replay_rebuilds_the_written_case_byte_for_byte(recorded, capsys):
    assert main(["--store", str(recorded.store.root), "replay", recorded.manifest.id, "--licode", str(recorded.licode)]) == 0
    assert "byte for byte" in capsys.readouterr().out
    replayed = next(manifest for manifest in recorded.store.manifests() if manifest.replays == recorded.manifest.id)
    assert (replayed.command, replayed.clock, replayed.cases) == ("replay", recorded.manifest.clock, recorded.manifest.cases)


def test_a_replay_that_writes_other_bytes_names_the_file_that_differs(recorded, capsys):
    case = recorded.manifest.cases[0]
    altered = case.model_copy(update={"files": {**case.files, "case.yaml": "0" * HASH_LENGTH}})
    forged = recorded.manifest.model_copy(update={"id": f"{recorded.manifest.id}-altered", "cases": (altered,)})
    recorded.store.write_manifest(forged)
    assert main(["--store", str(recorded.store.root), "replay", forged.id, "--licode", str(recorded.licode)]) == 1
    assert f"differs from {forged.id}: {case.key}/case.yaml differs" in capsys.readouterr().out


def test_only_a_build_replays(recorded, capsys):
    delivery = recorded.manifest.model_copy(update={"id": "deliver-recorded", "command": "deliver"})
    recorded.store.write_manifest(delivery)
    assert main(["--store", str(recorded.store.root), "replay", delivery.id, "--licode", str(recorded.licode)]) == 2
    assert "only builds replay" in capsys.readouterr().err
