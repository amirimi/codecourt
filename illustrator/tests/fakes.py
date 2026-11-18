"""Stand-ins for the repository, git and GitHub, the fixture check and the records."""

from dataclasses import dataclass, field

from illustrator.adapters.repository import Repository
from illustrator.domain.case import Case
from illustrator.domain.outcome import Record
from illustrator.domain.rulebook import Rulebook
from illustrator.services.ports import ClosedPull


@dataclass
class Store:
    """The real cases on disk, with writes kept in memory."""

    repository: Repository
    written: dict[str, tuple[str, str]] = field(default_factory=dict)

    def practice_order(self) -> tuple[str, ...]:
        return self.repository.practice_order()

    def read_case(self, key: str) -> Case:
        case = self.repository.read_case(key)
        if key in self.written:
            return case.model_copy(update={"illustrated": True})
        return case

    def case_yaml(self, key: str) -> str:
        return self.repository.case_yaml(key)

    def write_case(self, key: str, case_yaml: str, svg: str) -> None:
        self.written[key] = (case_yaml, svg)

    def rulebook(self) -> Rulebook:
        return self.repository.rulebook()


@dataclass
class FakeForge:
    branch: str = "main"
    open_cases: frozenset[str] = frozenset()
    changed: tuple[str, ...] = ()
    closed: tuple[ClosedPull, ...] = ()
    on_main: dict[str, str] = field(default_factory=dict)
    commits: list[str] = field(default_factory=list)
    pushed: list[str] = field(default_factory=list)
    started: list[str] = field(default_factory=list)
    pulls: list[tuple[str, str]] = field(default_factory=list)

    def current_branch(self) -> str:
        return self.branch

    def start_branch(self, branch: str) -> None:
        self.started.append(branch)
        self.branch = branch

    def switch_to(self, branch: str) -> None:
        self.branch = branch

    def changed_cases(self) -> tuple[str, ...]:
        return self.changed

    def commit_case(self, key: str, message: str) -> None:
        self.commits.append(key)

    def push(self, branch: str) -> None:
        self.pushed.append(branch)

    def open_pull(self, branch: str, title: str, body: str) -> str:
        self.pulls.append((title, body))
        return "https://github.com/amirimi/licode-prototype/pull/99"

    def cases_in_open_pulls(self) -> frozenset[str]:
        return self.open_cases

    def closed_pulls(self) -> tuple[ClosedPull, ...]:
        return self.closed

    def fetch_main(self) -> None:
        return None

    def text_on_main(self, path: str) -> str | None:
        return self.on_main.get(path)


@dataclass
class FakeCheck:
    passed: bool = True

    def run(self) -> tuple[bool, str]:
        return self.passed, "The fixtures load: 15 cases in 8 journeys."


@dataclass
class MemoryRecords:
    kept: dict[str, Record] = field(default_factory=dict)

    def save(self, record: Record) -> None:
        self.kept[record.outcome.case] = record

    def get(self, key: str) -> Record | None:
        return self.kept.get(key)

    def all(self) -> tuple[Record, ...]:
        return tuple(self.kept.values())


def unillustrated(text: str) -> str:
    """case.yaml as it was before its drawing, byte for byte: no illustration block and no scene line."""
    kept: list[str] = []
    inside = False
    for line in text.splitlines(keepends=True):
        if line.startswith("illustration:"):
            inside = True
            continue
        if inside and line.strip() and not line.startswith(" "):
            inside = False
        if inside or line.startswith("  scene: "):
            continue
        kept.append(line)
    return "".join(kept)


@dataclass
class UndrawnStore(Store):
    """The real cases, as if none had a drawing yet."""

    def read_case(self, key: str) -> Case:
        return self.repository.read_case(key).model_copy(update={"illustrated": key in self.written})

    def case_yaml(self, key: str) -> str:
        return unillustrated(self.repository.case_yaml(key))
