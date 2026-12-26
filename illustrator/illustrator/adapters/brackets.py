"""Puts back the closing brackets a reply lost. Claude Code checks a reply only once it is written, and hands over a
field it could not parse as one string. In the broken plans captured live, that string was a whole plan without its last
brace. Only brackets are ever added, and the schema then judges the reply as it judges any other."""

from __future__ import annotations

import json

from pydantic import BaseModel, ValidationError


CLOSERS = {"{": "}", "[": "]"}


def closed(text: str) -> str:
    """The text with each bracket closed: before a closer that belongs to an outer bracket, or at the end."""
    written: list[str] = []
    waiting: list[str] = []
    in_string, escaped = False, False
    for character in text:
        if in_string:
            in_string = escaped or character != '"'
            escaped = character == "\\" and not escaped
        elif character == '"':
            in_string = True
        elif character in CLOSERS:
            waiting.append(CLOSERS[character])
        elif character in CLOSERS.values():
            while waiting and waiting[-1] != character:
                written.append(waiting.pop())
            if waiting:
                waiting.pop()
        written.append(character)
    return "".join(written + waiting[::-1])


def put_back(reply: dict | list, path: tuple[int | str, ...], value: dict | list) -> None:
    holder = reply
    for step in path[:-1]:
        holder = holder[step]
    holder[path[-1]] = value


def unparsed(raw: str, output: type[BaseModel]) -> tuple[tuple[tuple[int | str, ...], str], ...]:
    """Where the reply holds text in place of an object or a list, and that text."""
    try:
        output.model_validate_json(raw)
    except ValidationError as invalid:
        broken = [(error["loc"], error["input"]) for error in invalid.errors()]
        return tuple((path, text) for path, text in broken if path and isinstance(text, str) and text.lstrip()[:1] in CLOSERS)
    return ()


def mended(raw: str, output: type[BaseModel]) -> str | None:
    """The reply with every such text closed and parsed, or None when that does not make it whole."""
    try:
        reply = json.loads(raw)
        for path, text in unparsed(raw, output):
            put_back(reply, path, json.loads(closed(text)))
        whole = json.dumps(reply)
        output.model_validate_json(whole)
    except ValueError:
        return None
    return whole
