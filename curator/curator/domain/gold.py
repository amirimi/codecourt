"""The pieces a judge is measured against, the owner's own labels for them, and what the measurement found
(docs/curator.md, "The Worth judge")."""

from __future__ import annotations

from typing import Literal, assert_never

from curator.domain.contracts import Frozen

Label = Literal["take", "leave"]
OwnerAnswer = Literal["take", "leave", "unsure", "open"]


class GoldPiece(Frozen):
    profile: str
    piece: str
    answer: Label
    owner: bool
    final: bool


class OwnerLabel(Frozen):
    """What the owner said of one piece. `unsure` takes the piece out of the measurement, and `open` is a comment on a
    piece the owner has not answered yet."""

    profile: str
    piece: str
    answer: OwnerAnswer
    comment: str

    def line(self) -> str:
        """The label as one line of `labels.txt`, its comment last."""
        return "\t".join([self.profile, self.piece, self.answer, " ".join(self.comment.split())])


def label_from(line: str) -> OwnerLabel:
    profile, piece, answer, comment = line.rstrip("\n").split("\t", 3)
    return OwnerLabel.model_validate({"profile": profile, "piece": piece, "answer": answer, "comment": comment})


class Measured(Frozen):
    """How often one version of the judge agreed, and the pieces it got wrong outside the final half."""

    judge: str
    good: int
    kept: int
    bad: int
    dropped: int
    unlabelled: int
    mistakes: tuple[str, ...]

    def qualified(self, keeps: float, drops: float) -> bool:
        """Whether the judge may decide: the owner has labelled their share, and both rates meet the bar."""
        return self.unlabelled == 0 and self.kept >= keeps * self.good and self.dropped >= drops * self.bad


def settled(gold: tuple[GoldPiece, ...], labels: tuple[OwnerLabel, ...]) -> dict[tuple[str, str], Label]:
    """Every gold piece that counts with its answer, which is the owner's where they gave one."""
    given = {(label.profile, label.piece): label.answer for label in labels}
    answers: dict[tuple[str, str], Label] = {}
    for piece in gold:
        key = (piece.profile, piece.piece)
        answer = given.get(key, "open")
        match answer:
            case "take" | "leave":
                answers[key] = answer
            case "open":
                answers[key] = piece.answer
            case "unsure":
                continue
            case _:
                assert_never(answer)
    return answers


def awaiting(gold: tuple[GoldPiece, ...], labels: tuple[OwnerLabel, ...]) -> tuple[GoldPiece, ...]:
    """The pieces the owner still has to answer."""
    given = {(label.profile, label.piece) for label in labels if label.answer != "open"}
    return tuple(piece for piece in gold if piece.owner and (piece.profile, piece.piece) not in given)


def measured(judge: str, gold: tuple[GoldPiece, ...], labels: tuple[OwnerLabel, ...], taken: dict[tuple[str, str], bool]) -> Measured:
    answers = settled(gold, labels)
    good = [key for key, answer in answers.items() if answer == "take"]
    bad = [key for key, answer in answers.items() if answer == "leave"]
    wrong = {*(key for key in good if not taken[key]), *(key for key in bad if taken[key])}
    return Measured(
        judge=judge,
        good=len(good),
        kept=sum(taken[key] for key in good),
        bad=len(bad),
        dropped=sum(not taken[key] for key in bad),
        unlabelled=len(awaiting(gold, labels)),
        mistakes=tuple(f"{piece.profile} {piece.piece}" for piece in gold if not piece.final and (piece.profile, piece.piece) in wrong),
    )
