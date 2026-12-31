"""A repository profile: written once when a repository is added, reviewed like code, and holding no per-case work."""

from __future__ import annotations

import re
from datetime import date
from pathlib import PurePosixPath
from importlib.resources.abc import Traversable
from typing import Literal

import yaml

from curator.domain.contracts import Frozen
from curator.domain.dependencies import SourceBuild


TRACK_KEY = re.compile(r"^[a-z0-9-]+$")

Language = Literal["python", "go"]


class TrackProfile(Frozen):
    """Where a repository's cases are grouped, and what a journey of them may be tagged. `topics` hold for every change
    to the repository. A theme holds only for a change whose own text uses one of the theme's words."""

    key: str
    paths: tuple[str, ...]
    topics: tuple[str, ...]
    themes: dict[str, tuple[str, ...]]


class Window(Frozen):
    since: date


class Source(Frozen):
    """Where a repository keeps its code and its tests, which is all that reading its function histories needs."""

    repository: str
    default_branch: str
    package_roots: tuple[str, ...]
    test_roots: tuple[str, ...]
    language: Language

    @property
    def key(self) -> str:
        return self.repository.replace("/", "-").lower()


class Profile(Frozen):
    repository: str
    project: str
    previous_names: tuple[str, ...]
    language: Language
    default_branch: str
    package_roots: tuple[str, ...]
    test_roots: tuple[str, ...]
    test_requirements: tuple[str, ...]
    test_extras: tuple[str, ...]
    source_builds: tuple[SourceBuild, ...] = ()
    history_file: str
    tag_pattern: str
    bug_labels: tuple[str, ...]
    license: str
    window: Window
    stdlib_allow: tuple[str, ...]
    tracks: tuple[TrackProfile, ...]
    default_track: str

    @property
    def source(self) -> Source:
        return Source(repository=self.repository, default_branch=self.default_branch, package_roots=self.package_roots, test_roots=self.test_roots, language=self.language)

    @property
    def key(self) -> str:
        return self.source.key

    @property
    def packages(self) -> frozenset[str]:
        """The top-level packages the project's own code imports as, one per package root."""
        return frozenset(PurePosixPath(root).name for root in self.package_roots)

    @property
    def name(self) -> str:
        return self.repository.split("/")[1]

    def track(self, key: str) -> TrackProfile | None:
        return next((track for track in self.tracks if track.key == key), None)

    def matches(self, track: TrackProfile, path: str) -> bool:
        """A track path matches with and without each package root's `src/` prefix."""
        bare = path.removeprefix("src/")
        return any(bare == entry.removeprefix("src/") for entry in track.paths)

    def track_for(self, paths: tuple[str, ...]) -> TrackProfile:
        for track in self.tracks:
            if any(self.matches(track, path) for path in paths):
                return track
        default = self.track(self.default_track)
        assert default is not None, f"{self.repository} names a default track it does not define"
        return default


class ProfileError(ValueError):
    pass


def load_profile(path: Traversable) -> Profile:
    profile = Profile.model_validate(yaml.safe_load(path.read_text()))
    if profile.track(profile.default_track) is None:
        raise ProfileError(f"{path.name} names the default track {profile.default_track}, which it does not define.")
    for track in profile.tracks:
        if not TRACK_KEY.match(track.key):
            raise ProfileError(f"{path.name} names the track {track.key!r}, which is not a slug.")
    return profile
