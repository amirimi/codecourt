"""`curator label`, `curator measure` and `curator judge`: the owner labels a share of the gold set, the Worth judge is
measured against it, and a judge that meets its bar decides the pieces the screen left."""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from curator.adapters.store import FileStore, WriterLock, append_line, read_lines, write_atomically
from curator.commands.scan import archive_folder, scan_folder, write_lines
from curator.commands.screen import evidence_of, shown
from curator.commands.wiring import CommandStopped, home, live_model, policy_and_profile, recorded_model
from curator.domain.gold import GoldPiece, Label, Measured, OwnerLabel, awaiting, measured
from curator.domain.policy import Policy
from curator.domain.screening import Screened
from curator.domain.worth import MODEL_DROPS, Judged
from curator.services.ports import ModelFailed, ModelLimited
from curator.services.worth import WorthJudge, page_source, worth_examples, worth_gold, worth_rules

RUN = "worth"
AT_ONCE = 3
KEYS: dict[str, Label] = {"t": "take", "l": "leave"}
QUIT = "q"


@dataclass(frozen=True)
class Asked:
    """One piece to put to the judge, with its page."""

    profile: str
    piece: str
    page: str


def judge_folder(store: FileStore) -> Path:
    return store.root / "judges" / RUN


def owner_labels(store: FileStore) -> tuple[OwnerLabel, ...]:
    return tuple(OwnerLabel.model_validate_json(line) for line in read_lines(judge_folder(store) / "labels.jsonl"))


def gold_pages(store: FileStore, policy: Policy, gold: tuple[GoldPiece, ...]) -> Iterable[Asked]:
    for key in sorted({piece.profile for piece in gold}):
        _, profile = policy_and_profile(key)
        pieces, evidence = evidence_of(FileStore(archive_folder(store, profile)), policy, profile)
        for piece in gold:
            if piece.profile == key:
                yield Asked(profile=key, piece=piece.piece, page=shown(pieces, piece.piece, evidence))


def worth_judge(store: FileStore, policy: Policy, arguments: argparse.Namespace) -> WorthJudge:
    model = recorded_model(store, policy, RUN, live_model(policy, arguments.via))
    return WorthJudge(model=model, model_id=policy.model.id, rules=worth_rules(worth_examples()), page_source=page_source())


def judged_all(judge: WorthJudge, asked: tuple[Asked, ...]) -> tuple[Judged | None, ...]:
    """Each piece's judgement in order, None where the model gave no usable reply. Replies are recorded, so a run that
    the usage limit stopped goes on from there."""

    def one(item: Asked) -> Judged | None:
        try:
            return judge.judge(item.piece, item.page)
        except ModelFailed:
            return None

    try:
        with ThreadPoolExecutor(AT_ONCE) as pool:
            return tuple(pool.map(one, asked))
    except ModelLimited as limited:
        raise CommandStopped(f"{limited}. Run the same command again then, and it goes on from here.") from limited


def answer_from(ask: Callable[[str], str]) -> Label | None:
    """The owner's answer, asked for until it is one the command knows, or None to stop."""
    while True:
        given = ask("take, leave or quit (t/l/q): ").strip().lower()[:1]
        if given == QUIT:
            return None
        if given in KEYS:
            return KEYS[given]


def run_label(arguments: argparse.Namespace) -> int:
    store = FileStore(arguments.store or home())
    policy, _ = policy_and_profile(worth_gold()[0].profile)
    waiting = awaiting(worth_gold(), owner_labels(store))
    pages = {(item.profile, item.piece): item.page for item in gold_pages(store, policy, waiting)}
    for number, piece in enumerate(waiting, start=1):
        print(f"\n{'=' * 80}\nPiece {number} of {len(waiting)}, from {piece.profile}\n\n{pages[(piece.profile, piece.piece)]}\n")
        answer = answer_from(input)
        if answer is None:
            break
        append_line(judge_folder(store) / "labels.jsonl", OwnerLabel(profile=piece.profile, piece=piece.piece, answer=answer).model_dump_json())
    left = len(awaiting(worth_gold(), owner_labels(store)))
    print(f"{left} pieces left to label")
    return 0


def measured_lines(found: Measured, passed: bool) -> list[str]:
    lines = [
        f"judge {found.judge}",
        f"kept {found.kept} of {found.good} pieces worth taking",
        f"dropped {found.dropped} of {found.bad} pieces with nothing to teach",
        *(f"mistake\t{mistake}" for mistake in found.mistakes),
    ]
    if found.unlabelled:
        lines.append(f"{found.unlabelled} pieces wait for the owner's label. Run `curator label`.")
    if passed:
        return [*lines, "qualified"]
    return [*lines, "not qualified, so it decides nothing"]


def run_measure(arguments: argparse.Namespace) -> int:
    store, gold = FileStore(arguments.store or home()), worth_gold()
    policy, _ = policy_and_profile(gold[0].profile)
    with WriterLock(store.root):
        judge = worth_judge(store, policy, arguments)
        asked = tuple(gold_pages(store, policy, gold))
        replies = judged_all(judge, asked)
        if None in replies:
            raise CommandStopped(f"the model gave no usable reply for {replies.count(None)} pieces. Run the command again to ask for those.")
        taken = {(item.profile, item.piece): reply is not None and reply.dropped is None for item, reply in zip(asked, replies, strict=True)}
        found = measured(judge.version(), gold, owner_labels(store), taken)
        write_atomically(judge_folder(store) / "measured.json", found.model_dump_json().encode())
    passed = found.qualified(policy.worth.keeps, policy.worth.drops)
    print("\n".join(measured_lines(found, passed)))
    if passed:
        return 0
    return 1


def refuse_unqualified(store: FileStore, policy: Policy, judge: WorthJudge) -> None:
    path = judge_folder(store) / "measured.json"
    if path.is_file():
        found = Measured.model_validate_json(path.read_text())
        if found.judge == judge.version() and found.qualified(policy.worth.keeps, policy.worth.drops):
            return
    raise CommandStopped(f"the Worth judge {judge.version()} has not met its bar, so it decides nothing. Run `curator measure`.")


def judged_lines(repository: str, found: tuple[Judged, ...], failed: int) -> list[str]:
    dropped = Counter(line.dropped for line in found)
    lines = [f"{repository}\t{len(found)} pieces judged, {dropped[None]} taken", *(f"{repository}\tdropped\t{reason}\t{dropped[reason]}" for reason in MODEL_DROPS if dropped[reason])]
    if failed:
        lines.append(f"{repository}\t{failed} pieces got no usable reply. Run the command again to ask for those.")
    return lines


def run_judge(arguments: argparse.Namespace) -> int:
    policy, profile = policy_and_profile(arguments.profile)
    store = FileStore(arguments.store or home())
    folder = scan_folder(store, profile)
    with WriterLock(store.root):
        judge = worth_judge(store, policy, arguments)
        refuse_unqualified(store, policy, judge)
        screen = tuple(Screened.model_validate_json(line) for line in read_lines(folder / "screen.jsonl"))
        if not screen:
            raise CommandStopped(f"{profile.repository} is not screened. Run `curator screen {arguments.profile}` first.")
        pieces, evidence = evidence_of(FileStore(archive_folder(store, profile)), policy, profile)
        asked = tuple(Asked(profile=arguments.profile, piece=line.key, page=shown(pieces, line.key, evidence)) for line in screen if line.dropped is None)
        replies = judged_all(judge, asked)
        found = tuple(reply for reply in replies if reply is not None)
        write_lines(folder / "worth.jsonl", found)
    print("\n".join(judged_lines(profile.repository, found, replies.count(None))))
    return 0
