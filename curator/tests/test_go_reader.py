"""Reading Go: a file's functions and methods, compared by their tokens without comments, and which paths are Go
source or Go tests. The search reads a Go repository's pairs through it."""

from dataclasses import dataclass

import pytest
from pydantic import ValidationError

from curator.adapters.package_data import profile_file
from curator.commands.wiring import CommandStopped, buildable
from curator.domain.corrections import pair_key
from curator.domain.go_reader import GoReader
from curator.domain.profile import Profile, Source, load_profile
from curator.services.lineage import is_test_path
from curator.services.search import search
from tests.test_search import HORIZON, BranchGit, Texts, merged

GO = Source(repository="example/server", default_branch="main", package_roots=(".",), test_roots=(), language="go")
SERVER = """package server

// Handle serves one request.
func (s *Server) Handle(path string) string {
\treturn path
}

func (l *List[T]) Push(item T) {
\tl.items = append(l.items, item)
}

func Clean(path string) string { return path }
"""


def test_functions_and_methods_are_named_by_receiver_type():
    assert set(GoReader().function_trees(SERVER)) == {"Server.Handle", "List.Push", "Clean"}


def test_comments_and_layout_leave_a_function_unchanged():
    reader = GoReader()
    plain = reader.function_trees("package p\n\nfunc F(x int) int {\n\treturn x + 1\n}\n")
    commented = reader.function_trees("package p\n\n// F adds one.\nfunc F(x int) int {\n\t// one\n\treturn x+1\n}\n")
    changed = reader.function_trees("package p\n\nfunc F(x int) int {\n\treturn x + 2\n}\n")
    assert plain == commented
    assert plain != changed


def test_a_file_with_a_syntax_error_has_no_functions():
    assert GoReader().function_trees("package p\n\nfunc F( {\n") == {}


@pytest.mark.parametrize(
    ("path", "source", "test"),
    [
        ("server/handler.go", True, False),
        ("server/handler_test.go", True, True),
        ("vendor/golang.org/x/net/http.go", False, False),
        ("server/testdata/sample.go", False, False),
        ("server/handler.py", False, False),
    ],
)
def test_go_source_and_test_files_are_read_from_the_path(path, source, test):
    reader = GoReader()
    assert reader.is_source(path) == source
    assert is_test_path(path, GO) == test


@dataclass
class GoGit(BranchGit):
    """A Go history whose one file and its test file sit in the `server` package."""

    def blob(self, commit: str, path: str) -> bytes | None:
        if path == "server/handler_test.go":
            pair = self.tests.get(commit)
            if pair is None:
                return None
            return pair[1].encode()
        return self.texts[commit].encode()

    def changed_paths(self, commit: str, parent: str) -> tuple[str, ...]:
        if commit in self.tests:
            return ("server/handler.go", "server/handler_test.go")
        return ("server/handler.go",)


def handler(body: str) -> str:
    return f"package server\n\nfunc (s *Server) Handle(path string) string {{\n\t{body}\n}}\n"


def test_a_go_fix_that_names_the_change_it_corrects_makes_a_pair():
    git = GoGit(
        texts={"base": handler("return path"), "ma": handler('return strings.Trim(path, "/")'), "mb": handler('return strings.TrimLeft(path, "/")')},
        tests={"mb": ("", "package server\n\nfunc TestHandle(t *testing.T) {\n\tif (&Server{}).Handle(\"/a/\") != \"a/\" {\n\t\tt.Fail()\n\t}\n}\n")},
        order=("base", "ma", "mb"),
    )
    pulls = (merged(12, "ma", 0, "Trim slashes"), merged(40, "mb", 30, "Keep the trailing slash", "This fixes a regression from #12."))
    found = search(git, Texts(pulls=pulls), GO, HORIZON)
    assert [(pair.link.kind, pair.key) for pair in found.pairs] == [("named", pair_key("server/handler.go", "Server.Handle", "ma", "mb"))]


def test_a_profile_names_python_or_go_and_nothing_else():
    document = load_profile_document()
    assert Profile.model_validate({**document, "language": "go"}).source.language == "go"
    with pytest.raises(ValidationError):
        Profile.model_validate({**document, "language": "rust"})


def test_a_go_profile_cannot_be_built_until_go_has_a_test_tier():
    document = load_profile_document()
    assert buildable(Profile.model_validate(document)).language == "python"
    with pytest.raises(CommandStopped):
        buildable(Profile.model_validate({**document, "language": "go"}))


def load_profile_document() -> dict:
    return load_profile(profile_file("jd-tenacity")).model_dump(mode="json")
