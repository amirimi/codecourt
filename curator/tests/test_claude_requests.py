"""What the `claude` binary is given for every stage, held to a recorded capture. The transport may change, and what
reaches the model may change only where the capture is changed with it."""

import json

import pytest
from inference.fake_claude import fake_claude, reply
from pydantic import BaseModel, JsonValue

from curator.commands.wiring import live_model
from curator.domain.drafts import BlindReview, FrameReply, RevealAnswer, RevealReview
from curator.domain.journey_copy import JourneyDraft
from curator.domain.search_copy import SearchEntry
from curator.services.compose.frame import BLIND_TOKENS, FRAME_TOKENS
from curator.services.compose.reveal import REVEAL_TOKENS, REVIEW_TOKENS
from curator.services.evaluate import EDITORIAL_TOKENS, EditorialAnswer
from curator.services.ports import ModelOutputInvalid, ModelRequest
from curator.services.search_copy import COPY_TOKENS
from tests.conftest import GOLDEN

CAPTURE = GOLDEN / "claude-requests.json"
STAGES: dict[str, tuple[type[BaseModel], int]] = {
    "frame": (FrameReply, FRAME_TOKENS),
    "review_blind": (BlindReview, BLIND_TOKENS),
    "reveal": (RevealAnswer, REVEAL_TOKENS),
    "review_reveal": (RevealReview, REVIEW_TOKENS),
    "editorial": (EditorialAnswer, EDITORIAL_TOKENS),
    "search_copy": (SearchEntry, COPY_TOKENS),
    "journey_copy": (JourneyDraft, COPY_TOKENS),
}


def plain(schema: JsonValue) -> JsonValue:
    """The schema without its titles, a constant as an enum of one value, and every enum without its type. The new
    transport drops the titles, writes a constant as an enum and gives each enum a type."""
    if isinstance(schema, list):
        return [plain(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    found = {key: plain(value) for key, value in schema.items() if key != "title" or not isinstance(value, str)}
    if "const" in found:
        found["enum"] = [found.pop("const")]
    if "enum" in found:
        found.pop("type", None)
    return found


@pytest.fixture
def given_to_claude(tmp_path, policy, monkeypatch):
    def given(stage: str) -> dict[str, JsonValue]:
        output, max_tokens = STAGES[stage]
        fake = fake_claude(tmp_path / "bin", reply('{"unread": true}'))
        monkeypatch.setenv("PATH", f"{fake.folder}:/usr/bin:/bin")
        monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat01-token")
        request = ModelRequest(stage=stage, system=f"the rules of {stage}", content=f"the brief of {stage}", tail="\n\nthe repair", cached=True, block=stage, max_tokens=max_tokens, seconds=20.0)
        live = live_model(policy, "claude-code")
        assert live is not None
        with pytest.raises(ModelOutputInvalid):
            live.exchange(request, output)
        found = fake.seen()
        options = found["options"]
        (text,) = found["message"]["content"]
        return {
            "system": found["system"],
            "user": text["text"],
            "schema": plain(json.loads(options["--json-schema"])),
            "model": options["--model"],
            "effort": options["--effort"],
            "max_tokens": found["environment"]["CLAUDE_CODE_MAX_OUTPUT_TOKENS"],
        }

    return given


@pytest.mark.parametrize("stage", STAGES)
def test_each_stage_gives_the_binary_what_the_capture_holds(given_to_claude, stage):
    captured = json.loads(CAPTURE.read_text())[stage]
    del captured["environment"]
    assert given_to_claude(stage) == {**captured, "schema": plain(captured["schema"])}
