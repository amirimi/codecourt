"""Shared anchors for the evidence tests: the sandbox image, built from a CodeCourt checkout so its harness is in the
context, used only when recording and in live tests."""

import subprocess
from pathlib import Path

from curator.adapters.sandbox import DockerSandbox
from curator.domain.policy import SandboxPolicy
from tests.conftest import PACKAGE


DOCKERFILE = PACKAGE / "sandbox" / "Dockerfile"
ALLOW = ("urllib.parse", "re", "collections", "functools", "itertools", "posixpath", "ipaddress", "base64", "codecs", "string")


def built_image(codecourt: Path) -> str:
    """Builds the sandbox image from the CodeCourt checkout and returns its digest."""
    subprocess.run(["docker", "build", "--quiet", "--file", str(DOCKERFILE), "--tag", "curator-sandbox", str(codecourt)], capture_output=True, check=True)
    inspected = subprocess.run(["docker", "image", "inspect", "curator-sandbox", "--format", "{{.Id}}"], capture_output=True, text=True, check=True)
    return inspected.stdout.strip()


def docker_sandbox(policy: SandboxPolicy, image: str) -> DockerSandbox:
    return DockerSandbox(
        image=image,
        memory=policy.memory,
        cpus=policy.cpus,
        batch_seconds=policy.batch_seconds,
        repeats=policy.repeats,
        stdlib_allow=ALLOW,
        pids_limit=64,
    )
