"""`curator figures`: counts the store's results into the file the Curator dashboard is drawn from."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from curator.adapters.package_data import policy_file, profile_file
from curator.adapters.store import FileStore, write_atomically
from curator.commands.wiring import home
from curator.domain.families import REGISTRY
from curator.domain.policy import load_policy
from curator.domain.profile import load_profile
from curator.services.figures import figures, read_results

FIGURES_VARIABLE = "CURATOR_FIGURES"
READABLE = 0o644


def figures_folder(store: FileStore) -> Path:
    configured = os.environ.get(FIGURES_VARIABLE, "")
    if configured:
        return Path(configured)
    return store.root / "figures"


def write_figures(store: FileStore) -> Path:
    """Every repository the store has started to scan, counted and written in one move."""
    enough = load_policy(policy_file(), REGISTRY).scan.enough
    folders = sorted(folder for folder in (store.root / "scans").glob("*") if folder.is_dir())
    every = tuple(read_results(load_profile(profile_file(folder.name)).repository, folder, store.root / "archive" / folder.name) for folder in folders)
    target = figures_folder(store) / "curator.prom"
    write_atomically(target, figures(every, enough).encode())
    target.chmod(READABLE)
    return target


def run_figures(arguments: argparse.Namespace) -> int:
    print(write_figures(FileStore(arguments.store or home())))
    return 0
