"""Stand-ins for the repository, git and GitHub, the fixture check, the records and the batch API."""

from dataclasses import dataclass, field

import yaml

from illustrator.adapters.repository import Repository
from illustrator.domain.case import Case
from illustrator.domain.outcome import Record
from illustrator.domain.rulebook import Rulebook
from illustrator.services.ports import BatchItem, BatchResult, ClosedPull, Pending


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
    branch: str = "illustrator/2026-11-07"
    open_cases: frozenset[str] = frozenset()
    changed: tuple[str, ...] = ()
    closed: tuple[ClosedPull, ...] = ()
    on_main: dict[str, str] = field(default_factory=dict)
    commits: list[str] = field(default_factory=list)
    pushed: list[str] = field(default_factory=list)
    pulls: list[tuple[str, str]] = field(default_factory=list)

    def current_branch(self) -> str:
        return self.branch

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
        return self.passed, "The fixtures load: 9 cases in 2 tracks."


@dataclass
class MemoryRecords:
    kept: dict[str, Record] = field(default_factory=dict)

    def save(self, record: Record) -> None:
        self.kept[record.outcome.case] = record

    def get(self, key: str) -> Record | None:
        return self.kept.get(key)

    def all(self) -> tuple[Record, ...]:
        return tuple(self.kept.values())


@dataclass
class MemoryPending:
    kept: dict[str, Pending] = field(default_factory=dict)

    def save(self, pending: Pending) -> None:
        self.kept[pending.case] = pending

    def drop(self, case: str) -> None:
        self.kept.pop(case, None)

    def all(self) -> tuple[Pending, ...]:
        return tuple(self.kept.values())


@dataclass
class FakeBatcher:
    replies: dict[str, str] = field(default_factory=dict)
    submitted: list[tuple[BatchItem, ...]] = field(default_factory=list)
    ended: bool = True

    def submit(self, items: tuple[BatchItem, ...]) -> str:
        self.submitted.append(items)
        return f"batch-{len(self.submitted)}"

    def collect(self, batch: str) -> dict[str, BatchResult] | None:
        if not self.ended:
            return None
        return {key: BatchResult(text=text, problem=None, input_tokens=1_000, output_tokens=500) for key, text in self.replies.items()}


def unillustrated(text: str) -> str:
    """case.yaml as it was before its drawing: no illustration block and no scene line."""
    document = yaml.safe_load(text)
    document.pop("illustration", None)
    for event in document["unwind"]:
        event.pop("scene", None)
    return yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=120)


@dataclass
class UndrawnStore(Store):
    """The real cases, as if none had a drawing yet."""

    def read_case(self, key: str) -> Case:
        return self.repository.read_case(key).model_copy(update={"illustrated": key in self.written})

    def case_yaml(self, key: str) -> str:
        return unillustrated(self.repository.case_yaml(key))
