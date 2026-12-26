"""Claude on the owner's subscription, through the `claude` binary on PATH.

`claude-launcher.sh` starts the binary with an empty home, the token the shell holds in `CLAUDE_CODE_OAUTH_TOKEN` and a
fixed list of settings. Nothing else of the shell reaches it, so it can never pick up an API key and bill one."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from pydantic import BaseModel
from pydantic_ai.models.claude_agent import ClaudeAgentModel, ClaudeAgentModelSettings
from pydantic_ai.providers.claude_agent import ClaudeAgentProvider

from inference.contracts import Effort, Reply, StructuredRequest
from inference.structured import structured_reply

LAUNCHER = Path(__file__).with_name("claude-launcher.sh")


def claude_installed() -> bool:
    """The binary runs from a folder of its own, where a relative PATH entry would find nothing."""
    binary = shutil.which("claude")
    return binary is not None and Path(binary).is_absolute()


def claude_code_reply(model: str, effort: Effort, request: StructuredRequest, output: type[BaseModel]) -> Reply:
    """One request in one process, with a home and a working folder of its own that are deleted afterwards."""
    with tempfile.TemporaryDirectory(prefix="inference-claude-", ignore_cleanup_errors=True) as scratch:
        home, workdir = Path(scratch) / "home", Path(scratch) / "work"
        home.mkdir()
        workdir.mkdir()
        provider = ClaudeAgentProvider(cli_path=LAUNCHER, cwd=workdir)
        settings = ClaudeAgentModelSettings(anthropic_effort=effort, claude_agent_config_dir=home)
        return structured_reply(ClaudeAgentModel(model, provider=provider), settings, request, output)
