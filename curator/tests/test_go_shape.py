"""The shape of Go source: declarations as units, the brackets of every block around a shown line, and the tests a
change added or edited. Excerpts of Go are cut and checked by it."""

import pytest

from curator.domain.code_shape import in_order_with_markers
from curator.domain.elision import by_name, changed_names, cut
from curator.domain.go_reader import GoReader
from curator.domain.hunks import marker_problem, member_lines

READER = GoReader()
SOURCE = """// Package server serves.
package server

import (
\t"fmt"
\t"strings"
)

const limit = 10

var (
\terrA = fmt.Errorf("a")
\terrB = fmt.Errorf("b")
)

// Server serves requests.
type Server struct {
\tname string
}

// Handle serves one request.
func (s *Server) Handle(path string) string {
\treturn strings.ToLower(clean(path))
}

func clean(path string) string {
\treturn path
}
"""


def test_every_declaration_is_a_unit_without_the_comment_above_it():
    found = [(unit.name, unit.start, unit.end) for unit in READER.units(SOURCE)]
    assert found == [
        ("package", 2, 2),
        ("import", 4, 7),
        ("limit", 9, 9),
        ("var (errA, ...)", 11, 14),
        ("Server", 17, 19),
        ("Server.Handle", 22, 24),
        ("clean", 26, 28),
    ]


def test_a_source_with_a_syntax_error_has_no_members_and_refuses_units():
    broken = "package p\n\nfunc F( {\n"
    assert not READER.parses(broken)
    assert READER.members(broken) is None
    assert READER.whole_statements(broken, ((1, 1),)) is None
    with pytest.raises(SyntaxError):
        READER.units(broken)


def test_the_names_a_unit_calls_and_the_names_it_mentions():
    assert READER.identifiers(SOURCE, calls_only=True)["Server.Handle"] == {"ToLower", "clean"}
    assert {"strings", "path", "Server"} <= READER.identifiers(SOURCE, calls_only=False)["Server.Handle"]


def test_changed_declarations_are_compared_by_name_and_text():
    altered, removed = changed_names(READER, SOURCE, SOURCE.replace("return path\n", 'return path + "/"\n').replace("const limit = 10\n", ""))
    assert (altered, removed) == ({"clean"}, {"limit"})


def test_the_smallest_elision_keeps_each_touched_declaration_whole():
    assert READER.whole_statements(SOURCE, ((23, 23), (27, 27))) == ((22, 24), (26, 28))
    assert READER.elision_problem(SOURCE, frozenset(range(22, 25))) is None
    assert "cut inside" in (READER.elision_problem(SOURCE, frozenset({22, 23})) or "")


def long_function() -> str:
    filler = "".join(f"\t\tstep{index}()\n" for index in range(12))
    return (
        "package p\n\n"
        "func (c *Conn) Close(ctx context.Context) error {\n"
        "\tif c.open {\n"
        f"{filler}"
        "\t\tc.stop()\n"
        "\t} else if c.idle {\n"
        f"{filler}"
        "\t}\n"
        "\tswitch c.state {\n"
        "\tcase ready:\n"
        f"{filler}"
        "\tdefault:\n"
        f"{filler}"
        "\t}\n"
        "\tc.group.Go(func() {\n"
        f"{filler}"
        "\t})\n"
        "\treturn nil\n"
        "}\n"
    )


def line_of(source: str, text: str, occurrence: int = 1) -> int:
    found = [number for number, line in enumerate(source.splitlines(), start=1) if line.strip() == text]
    return found[occurrence - 1]


@pytest.mark.parametrize(("occurrence", "headers"), [
    (1, ("if c.open {", "} else if c.idle {")),
    (2, ("} else if c.idle {", "}")),
    (3, ("switch c.state {", "case ready:", "}")),
    (4, ("switch c.state {", "default:", "}")),
    (5, ("c.group.Go(func() {", "})")),
])
def test_a_shown_line_brings_the_brackets_of_every_block_around_it(occurrence, headers):
    source = long_function()
    close = by_name(READER.units(source))["Conn.Close"]
    shown = member_lines(READER, source, close, frozenset({line_of(source, "step6()", occurrence)}), frozenset())
    cutting = cut(READER, source, {"Conn.Close"}, {"Conn.Close": shown})
    lines = [line.strip() for line in cutting.text.splitlines()]
    assert lines[0] == "func (c *Conn) Close(ctx context.Context) error {" and lines[-1] == "}"
    assert set(headers) <= set(lines)
    assert cutting.text.count("{") == cutting.text.count("}")
    assert READER.parses(cutting.text)
    assert in_order_with_markers(READER, cutting.text, source) is None
    assert marker_problem(READER, source, cutting.kept, cutting.markers) is None


def test_a_type_switch_keeps_its_own_braces():
    filler = "".join(f"\t\tstep{index}()\n" for index in range(12))
    source = "package p\n\nfunc Kind(v any) {\n\tswitch t := v.(type) {\n\tcase error:\n" + filler + "\tcase string:\n" + filler + "\t}\n}\n"
    kind = by_name(READER.units(source))["Kind"]
    shown = member_lines(READER, source, kind, frozenset({line_of(source, "step6()", 2)}), frozenset())
    assert {line_of(source, "switch t := v.(type) {"), line_of(source, "case string:"), len(source.splitlines()) - 1} <= shown


def test_a_marker_in_go_is_a_go_comment():
    source = long_function()
    close = by_name(READER.units(source))["Conn.Close"]
    shown = member_lines(READER, source, close, frozenset({line_of(source, "return nil")}), frozenset())
    text = cut(READER, source, {"Conn.Close"}, {"Conn.Close": shown}).text
    assert "// [" in text and "lines not shown]" in text and "# [" not in text


def test_a_marked_run_may_not_hide_a_closing_bracket():
    source = long_function()
    end = line_of(source, "}", 2)
    kept = ((3, end - 9), (end + 1, len(source.splitlines())))
    assert marker_problem(READER, source, kept, ((end - 8, end),)) is not None


def test_a_declaration_that_is_no_function_is_shown_whole():
    server = by_name(READER.units(SOURCE))["Server"]
    assert member_lines(READER, SOURCE, server, frozenset({18}), frozenset()) == frozenset({17, 18, 19})


TESTS_BEFORE = """package server

func TestKept(t *testing.T) { check(t) }

func TestEdited(t *testing.T) {
\tcheck(t)
}
"""
TESTS_AFTER = """package server

func TestMain(m *testing.M) { os.Exit(m.Run()) }

func Testable(t *testing.T) {}

func helper(t *testing.T) {}

func TestKept(t *testing.T) { check(t) } // unchanged

func TestEdited(t *testing.T) {
\tcheck(t, 1)
}

func (s) TestMethod(t *testing.T) {
\tcheck(t)
}

func (s) TestWithCase(t *testing.T, name string) {}

func TestAdded(t *testing.T) {}

func BenchmarkAdded(b *testing.B) {}
"""


def test_the_tests_a_change_added_then_those_it_edited():
    found = READER.changed_tests("server/server_test.go", TESTS_BEFORE, TESTS_AFTER)
    assert [(test.node, test.added) for test in found] == [
        ("server/server_test.go::s.TestMethod", True),
        ("server/server_test.go::TestAdded", True),
        ("server/server_test.go::TestEdited", False),
    ]
    assert (found[2].start, found[2].end) == (11, 13)


def test_a_test_file_with_a_syntax_error_changes_no_test():
    assert READER.changed_tests("a_test.go", None, "package p\n\nfunc TestA( {\n") == ()


def test_go_gives_the_harness_no_calls():
    assert READER.test_calls(TESTS_AFTER, "check", frozenset(range(1, 30)), 16) == ()


SPACED = """package p

// Target names the peer.
func Target() string {
	return "a"
}

// hidden says nothing.
func hidden() {}

// Parse reads a target.
// It may fail.
func Parse(raw string) error {
	for _, part := range split(raw) {
		check(part)
		if part == "" {
			return errEmpty
		}
		note(part)
	}
	return nil
}
"""


def test_a_shown_function_keeps_the_blank_line_above_its_comment():
    assert cut(READER, SPACED, {"Target", "Parse"}).text.startswith('func Target() string {\n\treturn "a"\n}\n\nfunc Parse(raw string) error {\n')


def test_a_run_before_a_closing_bracket_is_marked_inside_its_block():
    parse = by_name(READER.units(SPACED))["Parse"]
    shown = frozenset({parse.start, parse.start + 1, parse.start + 7, parse.end - 1, parse.end})
    assert cut(READER, SPACED, {"Parse"}, {"Parse": shown}).text == (
        "func Parse(raw string) error {\n\tfor _, part := range split(raw) {\n\t\t// [5 lines not shown]\n\t}\n\treturn nil\n}\n"
    )
