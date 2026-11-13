"""Shared anchors for the evidence tests: the harness LiCode ships, and the sandbox image used only when recording and
in live tests."""

import subprocess

from curator.adapters.sandbox import DockerSandbox
from curator.domain.policy import SandboxPolicy
from tests.conftest import CURATOR


REPOSITORY_ROOT = CURATOR.parent
HARNESS = REPOSITORY_ROOT / "app" / "evidence_harness.py"
DOCKERFILE = CURATOR / "curator" / "sandbox" / "Dockerfile"
ALLOW = ("urllib.parse", "re", "collections", "functools", "itertools", "posixpath", "ipaddress", "base64", "codecs", "string")


def built_image() -> str:
    """Builds the sandbox image from the repository root and returns its digest."""
    subprocess.run(["docker", "build", "--quiet", "--file", str(DOCKERFILE), "--tag", "curator-sandbox", str(REPOSITORY_ROOT)], capture_output=True, check=True)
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
