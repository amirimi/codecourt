"""A change's hunks are numbered across its files, a partial version applies only the kept ones to the base, and a
narrower option must keep some but not all of them."""

from curator.domain.change_hunks import change_hunks, kept_problem, partial_texts, parses

BEFORE = "def tag(name):\n    return name\n\n\ndef abi(soabi):\n    return soabi\n"
AFTER = "def tag(name):\n    return name.lower()\n\n\ndef abi(soabi):\n    return soabi.split('-')[1]\n"


def test_each_replaced_run_is_a_hunk_numbered_across_files_in_path_order():
    hunks = change_hunks({"pkg/tags.py": (BEFORE, AFTER), "pkg/a.py": ("x = 1\n", "x = 2\n")})
    assert [(hunk.number, hunk.path) for hunk in hunks] == [(1, "pkg/a.py"), (2, "pkg/tags.py"), (3, "pkg/tags.py")]


def test_a_partial_version_applies_only_the_kept_hunks_to_the_base():
    hunks = change_hunks({"pkg/tags.py": (BEFORE, AFTER)})
    texts = partial_texts({"pkg/tags.py": BEFORE}, hunks, (2,))
    assert texts == {"pkg/tags.py": "def tag(name):\n    return name\n\n\ndef abi(soabi):\n    return soabi.split('-')[1]\n"}
    assert parses("pkg/tags.py", texts["pkg/tags.py"])
    assert not parses("pkg/tags.py", "def abi(:\n")


def test_a_narrower_option_keeps_some_but_not_all_hunks_each_once():
    hunks = change_hunks({"pkg/tags.py": (BEFORE, AFTER)})
    assert kept_problem((1,), hunks) is None
    assert kept_problem((), hunks) is not None
    assert kept_problem((1, 2), hunks) is not None
    assert kept_problem((3,), hunks) is not None
    assert kept_problem((1, 1), hunks) is not None
