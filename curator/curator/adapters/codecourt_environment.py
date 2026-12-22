"""CodeCourt's own interpreter, which runs its checks on a fixture tree.

`uv` keeps the environment at `root`, built at the contract's Python from the checkout's pinned requirements, so the
owner's virtual environment is never read or changed and a worktree needs no link to one. Installing is idempotent:
a satisfied environment costs one quick `uv pip install`.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from curator.adapters.codecourt_contract import Checkout

INSTALL_SECONDS = 600


class EnvironmentFailed(RuntimeError):
    pass


def uv(command: list[str], cwd: Path) -> None:
    finished = subprocess.run(["uv", *command], cwd=cwd, capture_output=True, text=True, timeout=INSTALL_SECONDS, check=False)
    if finished.returncode != 0:
        raise EnvironmentFailed(f"uv {' '.join(command[:2])} failed: {finished.stderr.strip()}")


@dataclass(frozen=True)
class CodeCourtEnvironment:
    root: Path

    def python(self, checkout: Checkout) -> Path:
        interpreter = self.root / "bin" / "python"
        if not interpreter.is_file():
            uv(["venv", "--quiet", "--python", checkout.contract.python, str(self.root)], checkout.root)
        uv(["pip", "install", "--quiet", "--python", str(interpreter), "-r", str(checkout.requirements())], checkout.root)
        return interpreter
