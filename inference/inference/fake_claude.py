"""A stand-in for the `claude` binary that speaks the Agent SDK's stream protocol, for the tests of every tool that
uses this package. It keeps what it was given in `seen.json` beside itself and answers with one scripted reply."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

USAGE = {"input_tokens": 12, "output_tokens": 80, "cache_read_input_tokens": 3000, "cache_creation_input_tokens": 400}
SCRIPT = """#!{python}
import json, os, sys, time
from pathlib import Path
if "-v" in sys.argv or "--version" in sys.argv:
    print("2.1.358 (Claude Code)")
    sys.exit(0)
here = Path(__file__).parent
given = json.loads((here / "given.json").read_text())
options = dict(word.partition("=")[::2] for word in sys.argv[1:] if word.startswith("--"))
system = Path(options["--system-prompt-file"]).read_text()
def say(frame):
    sys.stdout.write(json.dumps({{"uuid": "u", "session_id": "s", **frame}}) + "\\n")
    sys.stdout.flush()
for line in sys.stdin:
    frame = json.loads(line)
    if frame["type"] == "control_request":
        say({{"type": "control_response", "response": {{"subtype": "success", "request_id": frame["request_id"], "response": {{}}}}}})
        continue
    if frame["type"] != "user":
        continue
    attempts = here / "attempts"
    attempts.write_text(attempts.read_text() + "x" if attempts.exists() else "x")
    seen = {{"options": options, "message": frame["message"], "environment": dict(os.environ), "workdir": sorted(os.listdir(".")), "system": system, "pid": os.getpid()}}
    (here / "seen.json").write_text(json.dumps(seen))
    time.sleep(given["sleep"])
    for answer in given["frames"]:
        say(answer)
    if given["exits"]:
        sys.exit(1)
"""


@dataclass(frozen=True)
class FakeClaude:
    folder: Path

    def seen(self) -> dict[str, object]:
        return json.loads((self.folder / "seen.json").read_text())

    def attempts(self) -> int:
        return len((self.folder / "attempts").read_text())


def event(body: dict[str, object]) -> dict[str, object]:
    return {"type": "stream_event", "parent_tool_use_id": None, "event": body}


def result(**fields: object) -> dict[str, object]:
    return {"type": "result", "subtype": "success", "duration_ms": 1, "duration_api_ms": 1, "is_error": False, "num_turns": 1, **fields}


def opening() -> dict[str, object]:
    return event({"type": "message_start", "message": {"id": "msg_01fake", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5", "content": [], "stop_reason": None, "stop_sequence": None, "usage": {**USAGE, "output_tokens": 1}}})


def closing(stop_reason: str) -> list[dict[str, object]]:
    return [event({"type": "message_delta", "delta": {"stop_reason": stop_reason, "stop_sequence": None}, "usage": USAGE}), event({"type": "message_stop"}), result()]


def refusal() -> list[dict[str, object]]:
    return [opening(), *closing("refusal")]


def reply(text: str, stop_reason: str = "tool_use") -> list[dict[str, object]]:
    """A whole reply through the `StructuredOutput` tool, as the binary streams one."""
    tool = {"type": "tool_use", "id": "toolu_1", "name": "StructuredOutput", "input": {}}
    return [
        opening(),
        event({"type": "content_block_start", "index": 0, "content_block": tool}),
        event({"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": text}}),
        event({"type": "content_block_stop", "index": 0}),
        *closing(stop_reason),
    ]


def rejected(resets_at: float | None) -> dict[str, object]:
    return {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": resets_at}}


def fake_claude(folder: Path, frames: list[dict[str, object]], sleep: float = 0.0, exits: bool = False) -> FakeClaude:
    """A folder holding an executable `claude`, to be put first on PATH."""
    folder.mkdir(parents=True, exist_ok=True)
    binary = folder / "claude"
    binary.write_text(SCRIPT.format(python=sys.executable))
    binary.chmod(0o755)
    (folder / "given.json").write_text(json.dumps({"frames": frames, "sleep": sleep, "exits": exits}))
    return FakeClaude(folder=folder)
