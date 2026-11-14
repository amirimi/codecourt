"""The text rules the prose gates apply: placeholders, sentence counts as LiCode's loader counts them, the tokens and
word runs the time gates compare, and the words no prose before a decision may hold."""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import pairwise

PLACEHOLDER = re.compile(r"\{([a-z]+):([^{}]+)\}")
PROSE_CODE = re.compile(r"`[^`]*`")
PROSE_SENTENCE_END = re.compile(r"[.?!](?=\s+[A-Z`])")
QUOTE_SENTENCE_END = re.compile(r"[.!?][\"')\]]*(?=\s|$)")
BACKTICKED = re.compile(r"`([^`]+)`")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
TOKEN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*[A-Za-z0-9_]|[A-Za-z0-9_]")
WORD = re.compile(r"[a-z0-9_]+")
ADVISORY_ID = re.compile(r"^(?:cve|ghsa)-", re.IGNORECASE)
INNER_CAPITAL = re.compile(r"[a-z][A-Z]")
FORBIDDEN = re.compile(
    r"\b(bugs?|buggy|fix|fixes|fixed|fixing|leaks?|leaked|leaking|leakage|vulnerable|vulnerabilit(?:y|ies)|"
    r"regress|regressed|regressions?|broke|broken|wrong|wrongly|unsafe|flaws?|flawed|revert|reverts|reverted|reverting|"
    r"cves?)\b",
    re.IGNORECASE,
)
ABSENCE = re.compile(
    r"\b(never|nothing|nobody|none of|untested|no one)\b"
    r"|\bno (?:test|tests|check|checks|caller|callers|code|review|reviews|reviewer|reviewers|report|reports|issue|issues|one)\b"
    r"|\b(?:did|does|do|was|were|has|have|had|is|are)(?:n't| not) (?:been |yet )?"
    r"(?:exist|tested|test|reviewed|review|checked|check|tried|try|covered|cover|discussed|mentioned|reported|considered)\b"
    r"|\bwithout (?:a |any )?(?:test|tests|review|check)\b",
    re.IGNORECASE,
)
STOP_WORDS = frozenset(
    ["a", "about", "above", "after", "again", "against", "all", "also", "am", "an", "and", "any", "are", "as", "at", "be", "because", "been", "before", "being", "below", "between", "both", "but", "by", "can", "could", "did", "do", "does", "doing", "down", "during", "each", "either", "else", "even", "ever", "every", "few", "for", "from", "further", "had", "has", "have", "having", "he", "her", "here", "hers", "him", "his", "how", "i", "if", "in", "into", "is", "it", "its", "itself", "just", "let", "may", "me", "might", "more", "most", "must", "my", "no", "nor", "not", "now", "of", "off", "on", "once", "one", "only", "or", "other", "our", "ours", "out", "over", "own", "per", "same", "shall", "she", "should", "so", "some", "such", "than", "that", "the", "their", "theirs", "them", "then", "there", "these", "they", "this", "those", "though", "through", "to", "too", "under", "until", "up", "upon", "us", "very", "via", "was", "we", "were", "what", "when", "where", "whether", "which", "while", "who", "whom", "whose", "why", "will", "with", "within", "without", "would", "yet", "you", "your"]
)


@dataclass(frozen=True)
class Placeholder:
    kind: str
    value: str


def placeholders(template: str) -> tuple[Placeholder, ...]:
    return tuple(Placeholder(kind=found.group(1), value=found.group(2)) for found in PLACEHOLDER.finditer(template))


def literal_parts(template: str) -> tuple[str, ...]:
    return tuple(PLACEHOLDER.split(template)[::3])


def follows_template(template: str, rendered: str) -> bool:
    """The rendered text keeps every literal part of its template, in order, and differs only where placeholders were."""
    pattern = "(.+?)".join(re.escape(part) for part in literal_parts(template))
    return re.fullmatch(pattern, rendered, re.DOTALL) is not None and PLACEHOLDER.search(rendered) is None


def prose_sentences(text: str) -> int:
    """Sentences as LiCode's loader counts prose: a stop followed by a space and a capital or backtick, outside code."""
    return len(PROSE_SENTENCE_END.findall(PROSE_CODE.sub("code", text.strip()))) + 1


def quote_sentences(text: str) -> int:
    """Sentences as LiCode's quote check counts them."""
    return len(QUOTE_SENTENCE_END.findall(text))


def numbers(text: str) -> frozenset[str]:
    return frozenset(NUMBER.findall(text))


def backticked(text: str) -> tuple[str, ...]:
    return tuple(BACKTICKED.findall(text))


def without_code(text: str) -> str:
    return PROSE_CODE.sub(" ", text)


def is_identifier_like(token: str) -> bool:
    """A token only a source could have supplied: one with a digit or an underscore, an inner capital, or an advisory
    identifier."""
    return (
        any(character.isdigit() for character in token)
        or "_" in token
        or INNER_CAPITAL.search(token) is not None
        or ADVISORY_ID.match(token) is not None
    )


def tokens(text: str) -> frozenset[str]:
    return frozenset(token.strip(".-") for token in TOKEN.findall(text))


def identifier_tokens(text: str) -> frozenset[str]:
    return frozenset(token for token in tokens(text) if is_identifier_like(token))


def content_words(text: str) -> tuple[str, ...]:
    """Lowercased words without stop words or single letters, each with a plural `s` removed. A single letter, as in
    "f-string", names nothing a later source could have taught."""
    words = []
    for word in WORD.findall(text.lower()):
        if word in STOP_WORDS or len(word) < 2:
            continue
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        words.append(word)
    return tuple(words)


def word_pairs(text: str) -> frozenset[tuple[str, str]]:
    words = content_words(text)
    return frozenset(pairwise(words))


def forbidden_words(text: str) -> tuple[str, ...]:
    return tuple(found.group(0) for found in FORBIDDEN.finditer(text))


def states_absence(text: str) -> bool:
    return ABSENCE.search(without_code(text)) is not None


def whole_word(needle: str, text: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(needle)}(?![\w-])", text, re.IGNORECASE) is not None
