"""The labelling page: what it shows the owner, what it saves, and whom it answers."""

import json
from collections.abc import Iterator
from http.client import HTTPConnection
from threading import Thread

import pytest

from curator.adapters.store import FileStore
from curator.commands.label import HOST, LabelServer, headed, owner_share
from curator.commands.worth import labels_file, owner_labels
from curator.domain.gold import OwnerLabel, label_from

FIRST, SECOND = owner_share()[:2]


@pytest.fixture
def server(tmp_path) -> Iterator[LabelServer]:
    with LabelServer(FileStore(tmp_path), 0, [{"profile": FIRST.profile, "piece": FIRST.piece, "sections": []}]) as served:
        Thread(target=served.serve_forever, daemon=True).start()
        yield served
        served.shutdown()


def sent(server: LabelServer, method: str, path: str, body: str | None = None, headers: dict[str, str] | None = None) -> tuple[int, bytes]:
    connection = HTTPConnection(HOST, server.server_port, timeout=5)
    connection.request(method, path, body, headers or {})
    reply = connection.getresponse()
    return reply.status, reply.read()


def given(piece: str, answer: str, comment: str = "") -> str:
    return json.dumps({"profile": FIRST.profile, "piece": piece, "answer": answer, "comment": comment})


JSON = {"Content-Type": "application/json"}


def test_an_answer_and_its_comment_are_saved_as_one_line_and_the_last_one_counts(server):
    assert sent(server, "POST", "/label", given(FIRST.piece, "leave"), JSON)[0] == 200
    assert sent(server, "POST", "/label", given(FIRST.piece, "take", "Good,\nbut\tlong"), JSON)[0] == 200
    assert labels_file(server.store).read_text() == f"{FIRST.profile}\t{FIRST.piece}\ttake\tGood, but long\n"
    assert owner_labels(server.store) == (OwnerLabel(profile=FIRST.profile, piece=FIRST.piece, answer="take", comment="Good, but long"),)


def test_a_label_without_a_comment_reads_back():
    label = OwnerLabel(profile="p", piece="1", answer="unsure", comment="")
    assert label_from(f"{label.line()}\n") == label


def test_the_page_gets_the_saved_labels_and_never_the_answers_already_given(server):
    sent(server, "POST", "/label", given(FIRST.piece, "take"), JSON)
    state = json.loads(sent(server, "GET", "/state")[1])
    assert [label["answer"] for label in state["labels"]] == ["take"]
    assert set(state["pieces"][0]) == {"profile", "piece", "sections"}


@pytest.mark.parametrize("body", [given("unknown", "take"), given(FIRST.piece, "maybe"), "nothing"])
def test_what_is_not_a_label_is_refused(server, body):
    assert sent(server, "POST", "/label", body, JSON)[0] == 400
    assert not labels_file(server.store).exists()


def test_another_site_can_neither_read_nor_write(server):
    assert sent(server, "GET", "/state", headers={"Host": "evil.example"})[0] == 403
    assert sent(server, "POST", "/label", given(FIRST.piece, "take"), {"Content-Type": "text/plain"})[0] == 403
    assert sent(server, "GET", "/other")[0] == 404


def test_a_section_is_split_into_its_title_and_the_rest():
    assert headed("## The code\n\n+++ a.py\n\n+one") == {"title": "The code", "body": "+++ a.py\n\n+one"}
