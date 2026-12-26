"""What the `claude` binary is given for every stage, held to a recorded capture. The transport may change, and what
reaches the model may change only where the capture is changed with it."""

import json
from pathlib import Path

import pytest
from pydantic import BaseModel

from curator.domain.drafts import BlindReview, FrameReply, RevealAnswer, RevealReview
from curator.domain.journey_copy import JourneyDraft
from curator.domain.search_copy import SearchEntry
from curator.services.compose.frame import BLIND_TOKENS, FRAME_TOKENS
from curator.services.compose.reveal import REVEAL_TOKENS, REVIEW_TOKENS
from curator.services.evaluate import EDITORIAL_TOKENS, EditorialAnswer
from curator.services.ports import ModelOutputInvalid, ModelRequest
from curator.services.search_copy import COPY_TOKENS
from tests.conftest import GOLDEN
from tests.test_claude_code_model import fake_claude, model, result, seen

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
SHELL_NAMES = {"PWD", "SHLVL", "_", "LC_CTYPE"}


def given_to_claude(folder: Path, policy, stage: str) -> dict[str, object]:
    output, max_tokens = STAGES[stage]
    binary = fake_claude(folder, result(structured_output={"unread": True}))
    request = ModelRequest(stage=stage, system=f"the rules of {stage}", content=f"the brief of {stage}", tail="\n\nthe repair", cached=True, block=stage, max_tokens=max_tokens, seconds=20.0)
    with pytest.raises(ModelOutputInvalid):
        model(binary, policy).exchange(request, output)
    found = seen(binary)
    arguments, environment = found["arguments"], found["environment"]
    return {
        "system": found["system"],
        "user": found["stdin"],
        "schema": json.loads(arguments[arguments.index("--json-schema") + 1]),
        "model": arguments[arguments.index("--model") + 1],
        "effort": arguments[arguments.index("--effort") + 1],
        "max_tokens": environment["CLAUDE_CODE_MAX_OUTPUT_TOKENS"],
        "environment": sorted(set(environment) - SHELL_NAMES),
    }


@pytest.mark.parametrize("stage", STAGES)
def test_each_stage_gives_the_binary_what_the_capture_holds(tmp_path, policy, stage):
    assert given_to_claude(tmp_path, policy, stage) == json.loads(CAPTURE.read_text())[stage]
