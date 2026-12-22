"""The live model over a replayed store: a copy of the reference store keeps every GitHub, git and sandbox answer and
none of the model's replies, and a build on it asks the model afresh while everything else answers from the copy,
with no network and no Docker. Its journey records keep the elements a later build is matched by."""

import socket
from dataclasses import dataclass
from pathlib import Path

import pytest

from curator.adapters.git_objects import ReplayGit
from curator.adapters.http import ReplayHttp
from curator.adapters.codecourt_case import CodeCourtCase
from curator.adapters.store import FileStore, copy_store, is_model_reply
from curator.commands.building import build_function
from curator.commands.wiring import policy_and_profile, published_by, recorded_time, stored_world_adapters
from curator.domain.policy import model_policy_sha256
from curator.services.funnel import FunctionReport
from curator.services.reference import REFERENCE, reference_tree
from curator.services.runs import journey_records
from tests.acceptance.test_reference_build import FROZEN
from tests.stub_model import FrozenReplies

RUN = "eval-build"


def model_replies(store: FileStore) -> list[Path]:
    return [path for path in sorted((store.root / "runs").glob("*/jobs/*.json")) if is_model_reply(path)]


def refuse_connection(sock: socket.socket, address: object) -> None:
    raise AssertionError(f"the build reached for the network at {address}")


@dataclass(frozen=True)
class World:
    copy: FileStore
    replies_before: list[Path]
    stub: FrozenReplies
    report: FunctionReport


@pytest.fixture(scope="module")
def world(tmp_path_factory, codecourt, codecourt_python) -> World:
    root = tmp_path_factory.mktemp("world")
    copy = copy_store(FileStore(FROZEN), root / "copy", keep_replies=False)
    replies_before = model_replies(copy)
    policy, profile = policy_and_profile(REFERENCE.profile)
    stub = FrozenReplies(source=FileStore(FROZEN), model_policy_sha256=model_policy_sha256(policy), model_id=policy.model.id)
    target = CodeCourtCase(profile=profile, checkout=codecourt, python=codecourt_python)
    adapters = stored_world_adapters(copy, profile, target, recorded_time(copy), stub, published_by(target))
    assert isinstance(adapters.http, ReplayHttp) and isinstance(adapters.git, ReplayGit)
    assert adapters.inner is None and not adapters.tests and adapters.mode() == "live_model"
    tree = reference_tree(codecourt.fixtures(), root / "fixtures")
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(socket.socket, "connect", refuse_connection)
        report = build_function(adapters, REFERENCE.profile, REFERENCE.function, tree, 3.0, RUN)
    return World(copy=copy, replies_before=replies_before, stub=stub, report=report)


def test_the_copy_keeps_every_answer_and_none_of_the_source_s_model_replies(world):
    assert model_replies(FileStore(FROZEN)) and world.replies_before == []
    assert (world.copy.root / "requests.jsonl").read_bytes() == (FROZEN / "requests.jsonl").read_bytes()


def test_the_build_asks_the_model_afresh_and_records_each_reply_under_its_own_run(world):
    assert world.stub.asked and {answered for _, answered in world.stub.asked} == {"key"}
    assert world.report.builds[0].passed
    assert {path.parent.parent.name for path in model_replies(world.copy)} == {RUN}
    assert len(model_replies(world.copy)) == len(world.stub.asked)


def test_the_journey_record_keeps_every_matched_element_and_slot_text(world):
    (record,) = journey_records(world.report.builds[0])
    assert (record.outcome, record.stage) == ("written", None)
    assert [option.role for decision in record.decisions for option in decision.options] == ["accept", "keep_existing"]
    assert record.beats and all(beat.id.startswith(record.decisions[0].cut) for beat in record.beats)
    slots = {slot.name: slot for slot in record.slots}
    assert slots["option:accept.detail"].text and slots["option:keep_existing.response"].claims
    assert any(slot.citations for slot in record.slots)
    assert record.gates and all(gate.passed for gate in record.gates)
    assert {review.rule for review in record.review} >= {"B1", "U1"}


def test_every_repair_round_sends_the_first_request_s_cached_block_byte_for_byte(world):
    repaired = [request for request in world.stub.requests if request.cached]
    assert [request.stage for request in repaired].count("reveal") == 2
    for block in {request.block for request in repaired}:
        sent = [(request.system.encode(), request.content.encode()) for request in repaired if request.block == block]
        assert all(each == sent[0] for each in sent), block


def test_each_live_request_is_journalled_with_its_block_and_cached_prefix(world):
    calls = world.copy.calls(RUN)
    assert [call.stage for call in calls] == [stage for stage, _ in world.stub.asked]
    assert all(call.answered for call in calls)
    reveals = [call for call in calls if call.stage == "reveal"]
    assert len(reveals) == 2 and len({call.block for call in reveals}) == 1 and len({call.prefix_sha256 for call in reveals}) == 1
    reviews = [call for call in calls if call.stage == "review_blind"]
    assert {call.block for call in reviews} == {"review_blind"}
