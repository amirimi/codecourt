"""Zero-model spike, part 3: of each function's code changes, how many did the project treat as behaviour changes,
judged from git alone. A code change counts as a tested change when the same commit adds or edits a test line that
names the function. Usage: tested.py <bare clone> <lineage json>"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import Counter
from functools import cache
from pathlib import Path

RUNNABLE_FROM = "2019-01-01"


def git(clone: str, *arguments: str) -> str:
    return subprocess.run(["git", "--git-dir", clone, *arguments], capture_output=True, text=True, check=False).stdout


@cache
def test_lines(clone: str, sha: str) -> tuple[str, ...]:
    """The added and removed lines of every test file a commit changed."""
    diff = git(clone, "show", "--format=", "--unified=0", sha, "--", "tests", "test", "testing", "*test_*.py", "*_test.py")
    return tuple(line[1:] for line in diff.splitlines() if line[:1] in "+-" and not line.startswith(("+++", "---")))


def main(clone: str, lineage: str) -> None:
    changes = json.loads(Path(lineage).read_text())
    tested: Counter[str] = Counter()
    tested_recent: Counter[str] = Counter()
    for key, items in changes.items():
        member = key.rsplit(".", 1)[-1].split("::")[-1]
        pattern = re.compile(rf"\b{re.escape(member)}\b")
        for item in items:
            if any(pattern.search(line) for line in test_lines(clone, item["sha"])):
                tested[key] += 1
                if item["when"] >= RUNNABLE_FROM:
                    tested_recent[key] += 1
    code_three = sum(1 for items in changes.values() if len(items) >= 3)
    share = sum(tested.values()) / max(1, sum(len(items) for items in changes.values()))
    print(json.dumps({
        "code_changes": sum(len(items) for items in changes.values()),
        "tested_share": round(share, 2),
        "functions_three_code_changes": code_three,
        "functions_three_tested_changes": sum(1 for value in tested.values() if value >= 3),
        "functions_three_tested_changes_since_2019": sum(1 for value in tested_recent.values() if value >= 3),
        "functions_two_tested_changes_since_2019": sum(1 for value in tested_recent.values() if value >= 2),
        "top": [(key.split("/")[-1], value, tested_recent[key]) for key, value in tested.most_common(5)],
    }))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
