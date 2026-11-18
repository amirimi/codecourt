"""Check every case and journey the way the app does when it starts, with no database and no server.

The curator and the illustrator run this against their drafts before opening a pull request, and CI runs the same
loader. A draft that fails here would stop the app from starting, so the message is the loader's own.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.challenges import check_challenges
from app.practice import FIXTURES, PracticeError, load_practice


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Validate the practice fixtures as startup does.")
    parser.add_argument("--root", type=Path, default=FIXTURES, help="The fixture directory to check.")
    arguments = parser.parse_args(argv)
    try:
        journeys = load_practice(arguments.root)
        check_challenges(journeys)
    except PracticeError as error:
        print(f"The fixtures are refused: {error}", file=sys.stderr)
        return 1
    cases = sum(len(journey.cases) for journey in journeys)
    print(f"The fixtures load: {cases} cases in {len(journeys)} journeys.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
