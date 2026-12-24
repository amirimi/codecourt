from app.check_fixtures import main
from app.practice import FIXTURES
from tests.support.catalogue import copy_catalogue, curated_cases, curated_journeys, journey_documents


def test_the_fixtures_on_main_pass_and_the_check_says_how_many_it_read(capsys):
    curated_folders = curated_cases()
    hand_cases = [path for path in (FIXTURES / "cases").iterdir() if path.is_dir() and path.name not in curated_folders]
    hand_journeys = [document for document in journey_documents() if document["key"] not in curated_journeys()]
    assert (len(hand_cases), len(hand_journeys)) == (15, 6)
    assert main([]) == 0
    assert f"{15 + len(curated_folders)} cases in {6 + len(curated_journeys())} journeys" in capsys.readouterr().out


def test_a_broken_case_fails_with_the_loaders_reason(tmp_path, capsys):
    root = copy_catalogue(tmp_path)
    drawing = root / "cases" / "shared-ssl-context" / "illustration.svg"
    drawing.write_text(drawing.read_text().replace("</svg>", "<script>alert(1)</script></svg>"))
    assert main(["--root", str(root)]) == 1
    assert "element script" in capsys.readouterr().err
