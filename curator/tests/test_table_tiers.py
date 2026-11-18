"""When the harness observes none of a change's inputs, the change's own tests run on the second tier."""

from dataclasses import dataclass, field
from datetime import date

from curator.domain.contracts import Observation, Probe
from curator.domain.policy import LineagePolicy
from curator.domain.profile import load_profile
from curator.services.lineage import lineages
from curator.services.observe import PackageFiles
from curator.services.ports import ProbeRun
from curator.services.table import RepositoryBudget, TableBuilder
from tests.conftest import CURATOR
from tests.test_lineage import HistoryGit


def observed(probe: Probe, revision: str, outcome: str) -> Observation:
    return Observation.model_validate(
        {"id": f"{probe.id}@{revision}", "probe_id": probe.id, "revision": revision, "outcome": outcome, "value": None, "exception": None, "detail": None, "lines": [], "used": {}, "harness_sha256": "h", "image": "i", "repeats": 2, "environment": None}
    )


@dataclass
class BlindSandbox:
    def observe(self, run: ProbeRun) -> tuple[Observation, ...]:
        return tuple(observed(probe, run.revision, "unharnessable") for probe in run.probes)


@dataclass
class SuiteStandIn:
    """Fails the change's own test before the change and passes it from the change on."""

    passing_from: str
    order: tuple[str, ...]
    asked: list[tuple[str, ...]] = field(default_factory=list)

    def observe(self, probes: tuple[Probe, ...], revisions: tuple[str, ...]) -> tuple[Observation, ...]:
        self.asked.append(revisions)
        found = []
        for revision in revisions:
            outcome = "failed"
            if self.order.index(revision) >= self.order.index(self.passing_from):
                outcome = "passed"
            found.extend(observed(probe, revision, outcome) for probe in probes)
        return tuple(found)


def test_unobserved_inputs_fall_to_the_change_s_own_test_whose_outcome_flips_at_the_change():
    order = ("c1", "c2", "c3")
    git = HistoryGit(
        texts={
            "c1": "def strip(url):\n    return True\n",
            "c2": "def strip(url):\n    return False\n",
            "c3": "def strip(url):\n    return False\n\n\ndef other():\n    pass\n",
        },
        tests={"c2": ("", "def test_strip():\n    assert strip('https://a') is False\n")},
        order=order,
    )
    profile = load_profile(CURATOR / "profiles" / "psf-requests.yaml").model_copy(update={"package_roots": ("pkg",), "test_roots": ("tests",)})
    found = next(item for item in lineages(git, profile, "c3", ()) if item.member == "strip")
    tier = SuiteStandIn(passing_from="c2", order=order)
    builder = TableBuilder(
        git=git,
        profile=profile,
        sandbox=BlindSandbox(),
        files=PackageFiles(git=git, roots=("pkg",)),
        tier=tier,
        limits=LineagePolicy(revisions=12, inputs=24, functions=10, sandbox_seconds=60, chain=4),
        repeats=2,
        budget=RepositoryBudget(seconds=60),
    )
    table = builder.build(found, date(2019, 1, 1))
    tests = [row for row in table.rows if row.tier == "tests"]
    assert [row.label for row in tests] == ["tests/test_mod.py::test_strip"]
    assert table.flips_at("c2") == (tests[0].key,)
    assert tier.asked == [table.revisions]


@dataclass
class ReversingSandbox:
    """Answers a batch in the reverse of the order it was asked, as a recorded batch under a sorted key may."""

    def observe(self, run: ProbeRun) -> tuple[Observation, ...]:
        found = []
        for probe in reversed(run.probes):
            item = observed(probe, run.revision, "value")
            found.append(item.model_copy(update={"value": probe.args[0]}))
        return tuple(found)


def test_cells_follow_each_observation_s_probe_whatever_order_a_batch_returns():
    order = ("c1", "c2")
    git = HistoryGit(
        texts={"c1": "def strip(url):\n    return True\n", "c2": "def strip(url):\n    return url\n"},
        tests={"c2": ("", "def test_strip():\n    assert strip('a') == 'a'\n    assert strip('b') == 'b'\n")},
        order=order,
    )
    profile = load_profile(CURATOR / "profiles" / "psf-requests.yaml").model_copy(update={"package_roots": ("pkg",), "test_roots": ("tests",)})
    found = next(item for item in lineages(git, profile, "c2", ()) if item.member == "strip")
    builder = TableBuilder(git=git, profile=profile, sandbox=ReversingSandbox(), files=PackageFiles(git=git, roots=("pkg",)), tier=None, limits=LineagePolicy(revisions=12, inputs=24, functions=10, sandbox_seconds=60, chain=4), repeats=2, budget=RepositoryBudget(seconds=60))
    table = builder.build(found, date(2019, 1, 1))
    assert {row.label: table.cell(row.key, "c2") for row in table.rows} == {'"a"': '"a"', '"b"': '"b"'}


@dataclass
class ByRevisionSandbox:
    """Returns one value per revision, whatever the input, and records each revision it was asked at."""

    values: dict[str, str]
    asked: list[str] = field(default_factory=list)

    def observe(self, run: ProbeRun) -> tuple[Observation, ...]:
        self.asked.append(run.revision)
        found = []
        for probe in run.probes:
            item = observed(probe, run.revision, "value")
            found.append(item.model_copy(update={"value": self.values[run.revision]}))
        return tuple(found)


def test_a_commit_that_leaves_the_function_alone_but_changes_its_result_makes_no_flip_at_the_next_change():
    order = ("c1", "c2", "c3")
    git = HistoryGit(
        texts={
            "c1": "def strip(url):\n    return helper(url)\n\n\ndef helper(url):\n    return 'a'\n",
            "c2": "def strip(url):\n    return helper(url)\n\n\ndef helper(url):\n    return 'b'\n",
            "c3": "def strip(url):\n    found = helper(url)\n    return found\n\n\ndef helper(url):\n    return 'b'\n",
        },
        tests={"c3": ("", "def test_strip():\n    assert strip('x') == 'b'\n")},
        order=order,
    )
    profile = load_profile(CURATOR / "profiles" / "psf-requests.yaml").model_copy(update={"package_roots": ("pkg",), "test_roots": ("tests",)})
    found = next(item for item in lineages(git, profile, "c3", ()) if item.member == "strip")
    sandbox = ByRevisionSandbox(values={"c1": "a", "c2": "b", "c3": "b"})
    builder = TableBuilder(git=git, profile=profile, sandbox=sandbox, files=PackageFiles(git=git, roots=("pkg",)), tier=None, limits=LineagePolicy(revisions=12, inputs=24, functions=10, sandbox_seconds=60, chain=4), repeats=2, budget=RepositoryBudget(seconds=60))
    table = builder.build(found, date(2019, 1, 1))
    assert table.revisions == ("c1", "c3")
    assert table.parents == {"c3": "c2"}
    assert "c2" in sandbox.asked
    assert table.flips_at("c3") == ()
