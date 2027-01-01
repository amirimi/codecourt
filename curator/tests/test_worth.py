"""The Worth judge: what it learns from, what it is asked, and when its reply drops a piece."""

from dataclasses import dataclass, field

import pytest

from curator.adapters.store import FileStore, write_atomically
from curator.commands.wiring import CommandStopped, policy_and_profile
from curator.commands.worth import judge_folder, refuse_unqualified
from curator.domain.contracts import Usage
from curator.domain.gold import GoldPiece, OwnerLabel, awaiting, measured
from curator.domain.worth import WorthReply, quotes_found, worth_drop
from curator.services.ports import Answer, ModelRequest
from curator.services.worth import WorthJudge, worth_examples, worth_gold, worth_rules

PAGE = "## The code\n\n-    return url\n+    return url.strip('/')\n\n[maintainer] This breaks   signed addresses."
TAKEN = WorthReply(quotes=("This breaks signed addresses.",), call="Trim or keep.", deciding_fact="Callers sign it.", lesson="A rewrite can break a signature.", reason="Both hold.", answer="take")
SPENT = Usage(requests=1, bytes=0, input_tokens=0, output_tokens=0, seconds=0.0, sandbox_seconds=0.0, cost_usd=0.0, cache_read_tokens=0, cache_write_tokens=0, provider="anthropic")


@dataclass
class Scripted:
    reply: WorthReply
    asked: list[ModelRequest] = field(default_factory=list)

    def ask(self, request: ModelRequest, output: type[Answer]) -> tuple[Answer, Usage]:
        self.asked.append(request)
        return output.model_validate(self.reply.model_dump()), SPENT


@pytest.mark.parametrize("quote", ["This breaks signed addresses.", "+    return url.strip('/')", "return url.strip('/')"])
def test_a_quote_is_found_whatever_its_spacing_or_diff_mark(quote):
    assert quotes_found((quote,), PAGE)


@pytest.mark.parametrize("quotes", [("This breaks every address.",), ("",), ("return url", "never written")])
def test_every_quote_has_to_be_on_the_page(quotes):
    assert not quotes_found(quotes, PAGE)


@pytest.mark.parametrize(
    ("changed", "dropped"),
    [
        ({}, None),
        ({"answer": "leave"}, "not_worth_it"),
        ({"answer": "unsure"}, "unsure"),
        ({"lesson": " "}, "unsure"),
        ({"quotes": ("never written",)}, "quote_missing"),
    ],
)
def test_a_piece_is_taken_only_on_a_full_answer_with_evidence(changed, dropped):
    assert worth_drop(TAKEN.model_copy(update=changed), PAGE) == dropped


def test_the_judge_asks_once_and_shows_the_rules_the_examples_and_the_page():
    model = Scripted(TAKEN)
    judge = WorthJudge(model=model, model_id="m", rules=worth_rules(worth_examples()), page_source="page")
    found = judge.judge("2-corrects-1", PAGE)
    assert (found.key, found.dropped, found.judge) == ("2-corrects-1", None, judge.version())
    assert len(model.asked) == 1
    assert PAGE in model.asked[0].content
    assert all(example.shown in model.asked[0].system for example in worth_examples())


def test_a_new_prompt_example_model_or_page_is_a_new_version():
    first = WorthJudge(model=Scripted(TAKEN), model_id="m", rules="rules", page_source="page")
    assert len({first.version(), *(WorthJudge(first.model, *parts).version() for parts in (("n", "rules", "page"), ("m", "others", "page"), ("m", "rules", "another")))}) == 4


def test_the_examples_teach_both_answers_from_evidence_they_show():
    examples = worth_examples()
    answers = [example.answer for example in examples]
    assert answers.count("take") >= 6
    assert answers.count("leave") >= 6
    for example in examples:
        assert quotes_found(example.quotes, example.shown), example.piece
        assert example.complete() == (example.answer == "take"), example.piece


GOLD = (
    GoldPiece(profile="p", piece="1", answer="take", owner=True, final=False),
    GoldPiece(profile="p", piece="2", answer="take", owner=False, final=True),
    GoldPiece(profile="p", piece="3", answer="leave", owner=False, final=False),
    GoldPiece(profile="p", piece="4", answer="leave", owner=False, final=True),
)
OWNED = (OwnerLabel(profile="p", piece="1", answer="take", comment=""),)


def taken(*pieces: str) -> dict[tuple[str, str], bool]:
    return {("p", piece.piece): piece.piece in pieces for piece in GOLD}


def test_a_judge_that_agrees_everywhere_qualifies():
    found = measured("v", GOLD, OWNED, taken("1", "2"))
    assert (found.kept, found.dropped, found.mistakes) == (2, 2, ())
    assert found.qualified(0.9, 0.8)


def test_mistakes_in_the_final_half_are_counted_and_not_named():
    found = measured("v", GOLD, OWNED, taken("3", "4"))
    assert (found.kept, found.dropped) == (0, 0)
    assert found.mistakes == ("p 1", "p 3")
    assert not found.qualified(0.9, 0.8)


def test_the_owner_s_answer_counts_over_the_one_in_the_file():
    found = measured("v", GOLD, (OwnerLabel(profile="p", piece="1", answer="leave", comment=""),), taken("2"))
    assert (found.good, found.kept, found.bad, found.dropped) == (1, 1, 3, 3)


def test_no_judge_qualifies_before_the_owner_has_labelled_their_share():
    found = measured("v", GOLD, (), taken("1", "2"))
    assert awaiting(GOLD, ()) == (GOLD[0],)
    assert not found.qualified(0.9, 0.8)


def test_the_gold_set_holds_no_example_and_gives_the_owner_both_answers():
    gold = worth_gold()
    names = {(piece.profile, piece.piece) for piece in gold}
    assert len(names) == len(gold)
    assert not names & {(example.repository.replace("/", "-"), example.piece) for example in worth_examples()}
    for share in ([piece for piece in gold if piece.owner], [piece for piece in gold if piece.final]):
        assert {piece.answer for piece in share} == {"take", "leave"}


def test_an_unsure_piece_is_left_out_and_a_bare_comment_is_not_an_answer():
    unsure = measured("v", GOLD, (OwnerLabel(profile="p", piece="1", answer="unsure", comment=""),), taken("2"))
    assert (unsure.good, unsure.kept, unsure.unlabelled) == (1, 1, 0)
    assert awaiting(GOLD, (OwnerLabel(profile="p", piece="1", answer="open", comment="Later."),)) == (GOLD[0],)


def test_only_the_measured_version_may_judge(tmp_path):
    store, judge = FileStore(tmp_path), WorthJudge(model=Scripted(TAKEN), model_id="m", rules="rules", page_source="page")
    policy, _ = policy_and_profile("psf-requests")
    with pytest.raises(CommandStopped, match="has not met its bar"):
        refuse_unqualified(store, policy, judge)
    path = judge_folder(store) / "measured.json"
    write_atomically(path, measured("another", GOLD, OWNED, taken("1", "2")).model_dump_json().encode())
    with pytest.raises(CommandStopped, match="has not met its bar"):
        refuse_unqualified(store, policy, judge)
    write_atomically(path, measured(judge.version(), GOLD, OWNED, taken("1", "2")).model_dump_json().encode())
    refuse_unqualified(store, policy, judge)
