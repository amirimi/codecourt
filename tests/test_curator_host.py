"""The curator's place on the server: its scripts parse, the check tests the limit that is installed, and nothing gives
its user a way into production's Docker."""

import re
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def folder(pytestconfig: pytest.Config) -> Path:
    return pytestconfig.rootpath / "deploy" / "curator"


@pytest.mark.parametrize("name", ["install", "check"])
def test_each_script_parses_and_can_be_run(folder, name):
    assert (folder / name).stat().st_mode & 0o111
    subprocess.run(["bash", "-n", str(folder / name)], check=True)


def test_the_check_expects_the_memory_limit_that_is_installed(folder):
    installed = re.search(r"^MemoryMax=(\d+)M$", (folder / "slice.conf").read_text(), re.MULTILINE)
    checked = re.search(r"^readonly MEMORY=\$\(\((\d+) \* 1024 \* 1024\)\)$", (folder / "check").read_text(), re.MULTILINE)
    assert installed is not None and checked is not None
    assert installed.group(1) == checked.group(1)


def test_the_packages_are_added_without_upgrading_or_restarting_anything(folder):
    text = (folder / "install").read_text()
    assert "NEEDRESTART_SUSPEND=1" in text
    assert "--no-upgrade" in text
    assert "apt-get upgrade" not in text


def test_the_user_never_joins_the_docker_group(folder):
    assert not re.search(r"usermod|gpasswd|adduser|--groups|docker\.sock", (folder / "install").read_text())


def test_the_disk_in_the_docs_is_the_disk_that_is_made(folder, pytestconfig):
    size = re.search(r"^readonly DISK_SIZE=(\d+)G$", (folder / "install").read_text(), re.MULTILINE)
    assert size is not None
    assert f"| Disk | {size.group(1)} GB for" in (pytestconfig.rootpath / "docs" / "deploy.md").read_text()


def test_the_curator_s_figures_folder_is_the_one_node_exporter_reads_and_the_check_tries(folder, pytestconfig):
    made = re.search(r"^readonly FIGURES=(/var/lib/codecourt-figures)/(\w+)$", (folder / "install").read_text(), re.MULTILINE)
    assert made is not None
    assert f"--collector.textfile.directory=/figures/{made.group(2)}\n" in (pytestconfig.rootpath / "compose.yaml").read_text()
    assert f"touch {made.group(1)}/{made.group(2)}/" in (folder / "check").read_text()
