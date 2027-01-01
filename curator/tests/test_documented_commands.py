"""Every command `docs/curator.md` lists exists with the arguments it gives: each row of the command table parses, and
its `--help` names every flag the row shows."""

import re
from pathlib import Path

import pytest

from curator.cli import parser

ROW = re.compile(r"^\| `(curator [^`]+)` \|")
PLACEHOLDER_VALUE = "1"


def documented(codecourt: Path) -> list[list[str]]:
    text = (codecourt / "docs" / "curator.md").read_text()
    section = text[text.index("### Commands\n") : text.index("### Where it runs")]
    return [found.group(1).split()[1:] for line in section.splitlines() if (found := ROW.match(line))]


def argv_for(words: list[str]) -> tuple[list[str], list[str]]:
    """The row as arguments the parser can read, each placeholder filled, and the flags it names."""
    argv: list[str] = []
    flags: list[str] = []
    for index, word in enumerate(words):
        if word.startswith("[") or (index and words[index - 1].startswith("--") and word.startswith("<")):
            continue
        if word.startswith("--"):
            flags.append(word)
            argv.append(word)
            if index + 1 < len(words) and words[index + 1].startswith("<"):
                argv.append(PLACEHOLDER_VALUE)
            continue
        if word.startswith("<"):
            argv.append(PLACEHOLDER_VALUE)
            continue
        argv.append(word)
    return argv, flags


def command_words(words: list[str]) -> list[str]:
    """The words that name the command: those before its first argument."""
    named = []
    for word in words:
        if word.startswith(("<", "-", "[")):
            break
        named.append(word)
    return named


def test_the_docs_list_every_command_the_parser_offers(codecourt):
    listed = {words[0] for words in documented(codecourt.root)}
    assert listed == {"lineage", "table", "build", "run", "replay", "status", "eval", "deliver", "record", "search", "scan", "archive", "screen", "label", "measure", "judge", "figures"}


def test_every_documented_row_parses_and_its_help_names_its_flags(codecourt, capsys):
    rows = documented(codecourt.root)
    assert rows
    for words in rows:
        argv, flags = argv_for(words)
        parser().parse_args(argv)
        with pytest.raises(SystemExit) as stopped:
            parser().parse_args([*command_words(words), "--help"])
        assert stopped.value.code == 0
        shown = capsys.readouterr().out
        for flag in flags:
            assert flag in shown, f"`curator {' '.join(words)}` names {flag}, which its help does not"
