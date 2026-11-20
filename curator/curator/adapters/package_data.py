"""The files the curator ships inside its package: the policy, the repository profiles and the prompts. They are read
as package resources, so an installed curator finds them wherever it runs."""

from __future__ import annotations

from importlib.resources import files
from importlib.resources.abc import Traversable

POLICY = "policy.yaml"
PROFILES = "profiles"
PROMPTS = "prompts"
PROFILE_SUFFIX = ".yaml"


def package() -> Traversable:
    return files("curator")


def policy_file() -> Traversable:
    return package() / POLICY


def profile_file(key: str) -> Traversable:
    return package() / PROFILES / f"{key}{PROFILE_SUFFIX}"


def profile_files() -> tuple[Traversable, ...]:
    found = (entry for entry in (package() / PROFILES).iterdir() if entry.name.endswith(PROFILE_SUFFIX))
    return tuple(sorted(found, key=lambda entry: entry.name))


def prompt_files() -> tuple[Traversable, ...]:
    return tuple(sorted((package() / PROMPTS).iterdir(), key=lambda entry: entry.name))
