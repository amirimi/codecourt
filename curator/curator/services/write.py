"""Writing rendered cases into a CodeCourt fixture tree, per section 12 of docs/curator.md.

The episode's cases are written in order, each into `cases/<key>/` with its draft's files and its bundle as
`evidence/bundle.json`. They are then placed together: appended, in order, to the first track whose paths match the
shown files, or to the profile's default track, each track holding at most eight cases and a full one continuing as
`<key>-2`, `<key>-3`. The number is part of the key and of nothing a reader sees. A track CodeCourt's `main` already
holds or has retired is closed, so new cases start the next numbered track and the catalogue on `main` is never
edited. A missing track is created with words and topics taken from the cases it holds, which delivery replaces with
the copywriter's, and with a `service` of up to four `def` lines the new cases show, most shared first, and added to
`journeys.yaml`. A case already placed is left where it is, so writing twice changes nothing. `journey_stats` rewrites the two journey lists of CodeCourt's `docs/journey-stats.sql` from the
tree's journeys, which delivery runs on the checkout it commits.
"""

from __future__ import annotations

import difflib
import re
from collections import Counter
from pathlib import Path, PurePosixPath

import yaml

from curator.domain.contracts import Bundle, CaseDraft
from curator.domain.journey_copy import JourneyDraft, Member, PublishedJourney, topics_for
from curator.domain.profile import Profile, TrackProfile

MAX_TRACK_CASES = 8
MAX_SERVICE = 4
DEF_LINE = re.compile(r"^(?:async\s+)?def\s+(\w+)\s*\(.*:$")
PUBLIC_FIELDS = ("title", "topic", "area", "situation", "context")


def write_file(path: Path, text: str) -> None:
    if path.is_file() and path.read_text() == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def case_folder(tree: Path, key: str) -> Path:
    folder = tree / "cases" / key
    assert folder.parent == tree / "cases" and key == PurePosixPath(key).name, f"{key} is not a case folder name"
    return folder


def write_case(draft: CaseDraft, bundle: Bundle, tree: Path) -> Path:
    assert bundle.case == draft.key, f"the bundle of {bundle.case} does not belong to {draft.key}"
    folder = case_folder(tree, draft.key)
    for draft_file in draft.files:
        relative = PurePosixPath(draft_file.path)
        assert not relative.is_absolute() and ".." not in relative.parts, f"{draft_file.path} leaves the case folder"
        write_file(folder / relative, draft_file.text)
    write_file(folder / "evidence" / "bundle.json", bundle.model_dump_json(indent=2) + "\n")
    return folder


def track_key(base: TrackProfile, index: int) -> str:
    if index == 1:
        return base.key
    return f"{base.key}-{index}"


def practice_tracks(tree: Path) -> list[str]:
    return list(yaml.safe_load((tree / "journeys.yaml").read_text())["journeys"])


def retired_tracks(tree: Path) -> frozenset[str]:
    """The keys of tracks CodeCourt merged into another. Their addresses move there, so no new track may take one."""
    return frozenset(yaml.safe_load((tree / "journeys.yaml").read_text()).get("moved", {}))


def track_cases(tree: Path, key: str) -> list[str] | None:
    path = tree / "journeys" / f"{key}.yaml"
    if not path.is_file():
        return None
    return list(yaml.safe_load(path.read_text())["cases"])


def holding_track(tree: Path, key: str) -> str | None:
    for track in practice_tracks(tree):
        cases = track_cases(tree, track)
        if cases is not None and key in cases:
            return track
    return None


def shown_lines(folder: Path) -> list[str]:
    """Every line CodeCourt serves of a case: the diff with its context, and each view, stripped."""
    document = yaml.safe_load((folder / "case.yaml").read_text())
    lines: list[str] = []
    for entry in document["files"]:
        before = (folder / entry["before"]).read_text().splitlines()
        after = (folder / entry["after"]).read_text().splitlines()
        for line in list(difflib.unified_diff(before, after, n=3, lineterm=""))[2:]:
            if not line.startswith("@@"):
                lines.append(line[1:].strip())
    for view in document["views"]:
        lines.extend(line.strip() for line in (folder / view["file"]).read_text().splitlines())
    return lines


def service(tree: Path, keys: tuple[str, ...]) -> list[dict[str, str]]:
    shared: Counter[str] = Counter()
    order: list[str] = []
    for key in keys:
        found = [line for line in dict.fromkeys(shown_lines(case_folder(tree, key))) if DEF_LINE.match(line)]
        shared.update(found)
        order.extend(line for line in found if line not in order)
    ranked = sorted(order, key=lambda line: (-shared[line], order.index(line)))[:MAX_SERVICE]
    parts = []
    for line in ranked:
        matched = DEF_LINE.match(line)
        assert matched is not None
        parts.append({"name": matched.group(1), "signature": line})
    return parts


def member(tree: Path, profile: Profile, key: str) -> Member:
    """A case as its journey may speak of it. Directions are offered before the call, and their echoes come after it."""
    document = yaml.safe_load((case_folder(tree, key) / "case.yaml").read_text())
    offered = [f"{direction['label']}: {direction['detail']}" for direction in document["directions"]]
    kept = [document["lesson"], *(direction["echo"] for direction in document["directions"])]
    kept += [f"{event['title']}. {event['text']}" for event in document.get("unwind") or ()]
    told = [str(document[name]) for name in PUBLIC_FIELDS if document.get(name)]
    return Member(
        key=key,
        project=profile.repository,
        title=document["title"],
        topic=document["topic"],
        public="\n".join([profile.repository, profile.name, profile.language, *told, *offered, *shown_lines(case_folder(tree, key))]),
        hidden="\n".join(kept),
    )


def members(tree: Path, profile: Profile, keys: tuple[str, ...]) -> tuple[Member, ...]:
    return tuple(member(tree, profile, key) for key in keys)


def published_journeys(tree: Path, keys: frozenset[str]) -> tuple[PublishedJourney, ...]:
    documents = [yaml.safe_load((tree / "journeys" / f"{key}.yaml").read_text()) for key in sorted(keys)]
    return tuple(PublishedJourney(title=each["title"], destination=each["destination"], introduction=each["introduction"]) for each in documents)


def save_journey(tree: Path, key: str, document: dict[str, object]) -> None:
    write_file(tree / "journeys" / f"{key}.yaml", yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=120))


def describe_track(tree: Path, profile: Profile, key: str, draft: JourneyDraft) -> None:
    """Give an open track the words written for it, and the topics its cases support now that every one has joined."""
    base = next(track for track in profile.tracks if key == track.key or key.startswith(f"{track.key}-"))
    document = yaml.safe_load((tree / "journeys" / f"{key}.yaml").read_text())
    held = members(tree, profile, tuple(document["cases"]))
    words = {"title": draft.title, "destination": draft.destination, "introduction": draft.introduction}
    save_journey(tree, key, {**document, **words, "topics": list(topics_for(base, held))})


def create_track(tree: Path, profile: Profile, base: TrackProfile, index: int, keys: tuple[str, ...]) -> None:
    key = track_key(base, index)
    held = members(tree, profile, keys)
    first = yaml.safe_load((case_folder(tree, keys[0]) / "case.yaml").read_text())
    document = {
        "key": key,
        "title": f"{profile.name}: {held[0].topic}",
        "destination": f"Decide on a change to {profile.repository}: {held[0].title}",
        "introduction": first["situation"],
        "service": service(tree, keys),
        "topics": list(topics_for(base, held)),
        "cases": list(keys),
    }
    save_journey(tree, key, document)
    listed = practice_tracks(tree)
    if key not in listed:
        practice = tree / "journeys.yaml"
        text = practice.read_text()
        if not text.endswith("\n"):
            text += "\n"
        write_file(practice, f"{text}  - {key}\n")
        if practice_tracks(tree) != [*listed, key]:
            write_file(practice, yaml.safe_dump({**yaml.safe_load(text), "journeys": [*listed, key]}, sort_keys=False))


def append_cases(tree: Path, key: str, keys: tuple[str, ...]) -> None:
    path = tree / "journeys" / f"{key}.yaml"
    original = path.read_text()
    document = yaml.safe_load(original)
    wanted = [*document["cases"], *keys]
    text = original
    if not text.endswith("\n"):
        text += "\n"
    text += "".join(f"  - {case}\n" for case in keys)
    try:
        appended = yaml.safe_load(text)
    except yaml.YAMLError:
        appended = None
    if isinstance(appended, dict) and appended.get("cases") == wanted:
        write_file(path, text)
        return
    document["cases"] = wanted
    write_file(path, yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=120))


def published_tracks(fixtures: Path) -> frozenset[str]:
    """The tracks a fixture tree lists."""
    return frozenset(practice_tracks(fixtures))


def closed_tracks(fixtures: Path) -> frozenset[str]:
    """The track keys no new case may join or take when the tree is CodeCourt's own: those it lists and those it
    retired."""
    return published_tracks(fixtures) | retired_tracks(fixtures)


def place(tree: Path, profile: Profile, keys: tuple[str, ...], paths: tuple[str, ...], closed: frozenset[str]) -> str:
    """Put cases, in order, into one track with room for all of them that is not closed, and return that track's
    key."""
    base = profile.track_for(paths)
    placed = [track for key in keys if (track := holding_track(tree, key)) is not None]
    waiting = tuple(key for key in keys if holding_track(tree, key) is None)
    if not waiting:
        return placed[0]
    index = 1
    while True:
        key = track_key(base, index)
        if key in closed:
            index += 1
            continue
        cases = track_cases(tree, key)
        if cases is None:
            create_track(tree, profile, base, index, waiting)
            return key
        if (not placed or placed[0] == key) and len(cases) + len(waiting) <= MAX_TRACK_CASES:
            append_cases(tree, key, waiting)
            return key
        index += 1


def write(cases: tuple[tuple[CaseDraft, Bundle], ...], tree: Path, profile: Profile, closed: frozenset[str]) -> str:
    """Write an episode's cases into the fixture tree and place them together outside the closed tracks, returning the
    track that holds them."""
    assert cases, "write needs at least one case"
    for draft, bundle in cases:
        write_case(draft, bundle, tree)
    paths = tuple(dict.fromkeys(excerpt.path for _, bundle in cases for excerpt in bundle.excerpts if excerpt.kind == "change"))
    return place(tree, profile, tuple(draft.key for draft, _ in cases), paths, closed)


MEMBERS_START = "WITH members (journey_key, case_key) AS (\n    VALUES\n"
POSITIONS_START = "WITH positions (journey_key, position, case_key) AS (\n    VALUES\n"
VALUES_END = "\n)"


def journey_order(tree: Path) -> list[tuple[str, list[str]]]:
    """Each journey with its cases, in the order `journeys.yaml` lists the journeys."""
    found = []
    for key in practice_tracks(tree):
        cases = track_cases(tree, key)
        assert cases is not None, f"journeys.yaml lists {key}, which has no journey file"
        found.append((key, cases))
    return found


def replaced_values(text: str, start: str, rows: list[str]) -> str:
    opened = text.index(start) + len(start)
    closed = text.index(VALUES_END, opened)
    return text[:opened] + ",\n".join(f"        {row}" for row in rows) + text[closed:]


def journey_stats(tree: Path, stats: Path) -> None:
    """The stats file's `members` and `positions` lists, one row per case of each journey in file order."""
    journeys = journey_order(tree)
    members = [f"('{key}', '{case}')" for key, cases in journeys for case in cases]
    positions = [f"('{key}', {index}, '{case}')" for key, cases in journeys for index, case in enumerate(cases, start=1)]
    text = replaced_values(replaced_values(stats.read_text(), MEMBERS_START, members), POSITIONS_START, positions)
    write_file(stats, text)
