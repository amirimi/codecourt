"""Every drawing the illustrator's layouts produce in its tests passes CodeCourt's own drawing allowlist. The two
projects share only these files, so neither imports the other."""

from pathlib import Path

import pytest

from app.illustration import load_drawing


GOLDEN = Path(__file__).parent.parent / "illustrator" / "tests" / "golden"


@pytest.mark.parametrize("path", sorted(GOLDEN.glob("*.svg")), ids=lambda path: path.stem)
def test_every_golden_drawing_passes_the_allowlist(path):
    drawing = load_drawing(path.read_text())
    assert drawing.parts


def test_the_golden_drawings_are_present():
    assert len(list(GOLDEN.glob("*.svg"))) >= 2
