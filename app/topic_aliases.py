"""Build `app/fixtures/topic_aliases.json` from a local clone of GitHub's `github/explore` repository.

Each featured topic in `topics/<name>/index.md` gives its canonical tag, a display name and the aliases GitHub folds
into it. The table is committed, because the app's server cannot reach `raw.githubusercontent.com`. Refresh it in a
pull request of its own:

    git clone --depth 1 --filter=blob:none --sparse https://github.com/github/explore.git /tmp/explore
    git -C /tmp/explore sparse-checkout set --no-cone '/topics/*/index.md'
    python -m app.topic_aliases /tmp/explore

The topic data is licensed CC-BY-4.0 by GitHub.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml


OUTPUT = Path(__file__).parent / "fixtures" / "topic_aliases.json"


@dataclass(frozen=True)
class ExploreTopic:
    tag: str
    display_name: str
    aliases: tuple[str, ...]


def front_matter(text: str) -> dict:
    _, block, _ = text.split("---", 2)
    loaded = yaml.safe_load(block)
    assert isinstance(loaded, dict), "A topic file starts with a front matter mapping."
    return loaded


def split_aliases(value: object) -> tuple[str, ...]:
    if not isinstance(value, str):
        return ()
    return tuple(alias.strip().lower() for alias in value.split(",") if alias.strip())


def read_topics(root: Path) -> list[ExploreTopic]:
    """Every featured topic under `root/topics`, sorted by tag."""
    topics = []
    for path in sorted((root / "topics").glob("*/index.md")):
        fields = front_matter(path.read_text())
        tag = str(fields["topic"]).strip().lower()
        display_name = str(fields.get("display_name") or tag).strip()
        topics.append(ExploreTopic(tag=tag, display_name=display_name, aliases=split_aliases(fields.get("aliases"))))
    return sorted(topics, key=lambda entry: entry.tag)


def alias_table(topics: list[ExploreTopic]) -> dict[str, dict[str, str]]:
    """Display names by canonical tag, and canonical tags by alias. A featured topic is never another's alias, and an
    alias two topics claim belongs to the first by name."""
    names = {entry.tag: entry.display_name for entry in topics}
    aliases: dict[str, str] = {}
    for entry in topics:
        for alias in entry.aliases:
            if alias in names or alias in aliases or alias == entry.tag:
                continue
            aliases[alias] = entry.tag
    return {"names": names, "aliases": aliases}


def main() -> None:
    table = alias_table(read_topics(Path(sys.argv[1])))
    OUTPUT.write_text(json.dumps(table, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    print(f"{len(table['names'])} topics and {len(table['aliases'])} aliases written to {OUTPUT}.")


if __name__ == "__main__":
    main()
