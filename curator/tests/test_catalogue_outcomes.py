"""The catalogue's record outcomes, read from every case of a fixture tree whatever its repository, for the balance of
held and corrected challenges."""

from pathlib import Path

import yaml

from curator.adapters.licode_case import catalogue_outcomes


def case(tree: Path, key: str, document: dict[str, object]) -> None:
    folder = tree / "cases" / key
    folder.mkdir(parents=True)
    (folder / "case.yaml").write_text(yaml.safe_dump({"key": key, **document}))


def test_every_case_that_names_an_outcome_is_counted_from_every_repository(tmp_path):
    case(tmp_path, "a", {"repository": "psf/requests", "record": {"outcome": "merged_then_fixed"}})
    case(tmp_path, "b", {"repository": "django/django", "record": {"outcome": "merged"}})
    case(tmp_path, "c", {"repository": "example/service"})
    (tmp_path / "cases" / "d").mkdir()
    assert catalogue_outcomes(tmp_path) == ("merged_then_fixed", "merged")

