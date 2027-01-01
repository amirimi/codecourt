"""`curator label`: one page on this machine where the owner labels their share of the gold set. Every answer and comment
is saved to `labels.txt` as it is given, and the page never receives the answers already in the gold set."""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from threading import Lock

from pydantic import ValidationError

from curator.adapters.store import FileStore, write_atomically
from curator.commands.scan import archive_folder
from curator.commands.screen import evidence_of
from curator.commands.wiring import CommandStopped, home, policy_and_profile
from curator.commands.worth import labels_file, owner_labels
from curator.domain.gold import GoldPiece, OwnerLabel
from curator.domain.screening import piece_key
from curator.services.pages import sections
from curator.services.worth import worth_gold

HOST = "127.0.0.1"
PORT = 8765
JSON = "application/json"
LARGEST_LABEL = 20_000


def owner_share() -> tuple[GoldPiece, ...]:
    return tuple(piece for piece in worth_gold() if piece.owner)


def headed(section: str) -> dict[str, str]:
    title, _, body = section.partition("\n\n")
    return {"title": title.removeprefix("## "), "body": body}


def shown_pieces(store: FileStore, gold: tuple[GoldPiece, ...]) -> Iterator[dict[str, object]]:
    """Each piece as the page shows it, without the answer the gold set holds."""
    found: dict[tuple[str, str], list[dict[str, str]]] = {}
    for key in {piece.profile for piece in gold}:
        policy, profile = policy_and_profile(key)
        pieces, evidence = evidence_of(FileStore(archive_folder(store, profile)), policy, profile)
        found |= {(key, piece_key(piece)): [headed(part) for part in sections(piece, evidence)] for piece in pieces if any((key, piece_key(piece)) == (held.profile, held.piece) for held in gold)}
    for piece in gold:
        yield {"profile": piece.profile, "piece": piece.piece, "sections": found[(piece.profile, piece.piece)]}


def save_label(store: FileStore, label: OwnerLabel) -> None:
    """The label in place of any earlier one for its piece."""
    if (label.profile, label.piece) not in {(piece.profile, piece.piece) for piece in owner_share()}:
        raise CommandStopped(f"{label.profile} {label.piece} is not a piece the owner labels")
    kept = [held for held in owner_labels(store) if (held.profile, held.piece) != (label.profile, label.piece)]
    write_atomically(labels_file(store), "".join(f"{held.line()}\n" for held in (*kept, label)).encode())


class LabelServer(ThreadingHTTPServer):
    """Answers this machine only, and saves one label at a time."""

    def __init__(self, store: FileStore, port: int, pieces: list[dict[str, object]]) -> None:
        super().__init__((HOST, port), LabelPage)
        self.store = store
        self.pieces = pieces
        self.saving = Lock()
        self.page = files("curator").joinpath("judges", "label.html").read_bytes()

    def address(self) -> str:
        return f"{HOST}:{self.server_port}"

    def state(self) -> bytes:
        labels = [label.model_dump(include={"profile", "piece", "answer", "comment"}) for label in owner_labels(self.store)]
        return json.dumps({"pieces": self.pieces, "labels": labels, "file": str(labels_file(self.store))}).encode()


class LabelPage(BaseHTTPRequestHandler):
    server: LabelServer

    def answer(self, status: int, kind: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def asked_here(self) -> bool:
        """Whether the request names this address, which a page on another site cannot do."""
        return self.headers.get("Host") == self.server.address()

    def do_GET(self) -> None:
        if not self.asked_here():
            self.answer(403, JSON, b"{}")
        elif self.path == "/":
            self.answer(200, "text/html; charset=utf-8", self.server.page)
        elif self.path == "/state":
            self.answer(200, JSON, self.server.state())
        else:
            self.answer(404, JSON, b"{}")

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        if not self.asked_here() or self.headers.get("Content-Type") != JSON or length > LARGEST_LABEL:
            self.answer(403, JSON, b"{}")
            return
        try:
            label = OwnerLabel.model_validate_json(self.rfile.read(length))
            with self.server.saving:
                save_label(self.server.store, label)
        except (ValidationError, CommandStopped):
            self.answer(400, JSON, b"{}")
            return
        self.answer(200, JSON, b"{}")

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        """Requests are not logged."""


def run_label(arguments: argparse.Namespace) -> int:
    store = FileStore(arguments.store or home())
    pieces = list(shown_pieces(store, owner_share()))
    try:
        server = LabelServer(store, PORT, pieces)
    except OSError as taken:
        raise CommandStopped(f"port {PORT} on this machine is in use, probably by another `curator label`") from taken
    with server:
        print(f"Label at http://{server.address()}\nAnswers are saved to {labels_file(store)}", flush=True)
        server.serve_forever()
    return 0
