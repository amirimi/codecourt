import json

import pytest
from pydantic import ValidationError

from curator.adapters.http import ReplayHttp
from curator.domain.contracts import Cut, Option, RecordedResponse
from curator.services.ports import ReplayMiss
from tests.conftest import REFERENCE


API = "https://api.github.com/repos/psf/requests"


def test_every_recorded_response_of_the_reference_episode_loads_and_resolves_to_its_bytes(golden_store):
    lines = (REFERENCE / "requests.jsonl").read_text().splitlines()
    assert lines
    for line in lines:
        recorded = RecordedResponse.model_validate_json(line)
        assert golden_store.has_object(recorded.object_sha256)
        assert recorded.status == 200


def test_replay_serves_the_fix_as_github_sent_it_and_refuses_an_unrecorded_request(golden_store):
    http = ReplayHttp(golden_store)
    pull = json.loads(http.get(f"{API}/pulls/4851", {}).body)
    assert pull["merge_commit_sha"] == "eaab47f033cae3bd443abb6707dfc30ae3482c36"
    assert pull["head"]["sha"] == "ea9436a5d6a5934a906e91202349aabf9af75d15"
    with pytest.raises(ReplayMiss):
        http.get(f"{API}/pulls/1", {})


def test_a_record_refuses_a_field_it_does_not_declare():
    with pytest.raises(ValidationError):
        Option(role="accept", label="a", detail="b", cites=(), grounding="participant", response=(), stance="accept")


def test_a_cut_needs_no_pull_request_and_no_code():
    cut = Cut(
        id="cut_1",
        family="stub",
        subject="av_0000000000000000",
        subject_title=None,
        code=None,
        boundary="2020-01-01T00:00:00Z",
        boundary_basis="ev_1",
        admitted=("av_0000000000000000",),
        excluded=(),
        prerequisite=None,
    )
    assert cut.code is None
    assert cut.schema_version == 1
