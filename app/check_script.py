from __future__ import annotations

import json
import pprint


SCRIPT_NAME = "check.py"


def compose_script(
    harness_source: str,
    sources: dict[str, str],
    check: str,
    recorded: dict[str, object] | None,
    regression_test: str,
) -> str:
    """The one script a run executes and an export hands over, differing only in RECORDED."""
    return "\n".join(
        (
            harness_source.rstrip("\n"),
            "",
            "",
            f"CHECK = {check!r}",
            f"SOURCES = {literal(sources)}",
            f"RECORDED = {literal(recorded)}",
            "",
            "",
            regression_test.rstrip("\n"),
            "",
            "",
            'if __name__ == "__main__":',
            "    sys.exit(main(SOURCES, CHECK, RECORDED))",
            "",
        )
    )


def literal(value: object) -> str:
    return pprint.pformat(value, width=100, sort_dicts=True)


def observation_document(stdout: str) -> dict[str, object] | None:
    """The observation a check script printed, when stdout holds one JSON object with a `versions` object.

    Python 3.12 raises RecursionError for deeply nested JSON where later versions raise a decode error, and either
    way stdout holds no observation.
    """
    try:
        document = json.loads(stdout)
    except (json.JSONDecodeError, RecursionError):
        return None
    if isinstance(document, dict) and isinstance(document.get("versions"), dict):
        return document
    return None
