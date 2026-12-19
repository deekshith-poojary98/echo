"""Regression tests for the WARN / suggestion issues #124, #126, #127, #132–#137, #139, #141, #142."""

from __future__ import annotations

import io
from contextlib import redirect_stdout

import pytest
from helpers import run_echo, run_echo_file

from echo.cli.main import run_file
from echo.runtime.host import Host

from echo.lsp.protocol import codepoint_to_utf16, utf16_to_codepoint
from test_open_issue_blockers import (
    _drive,
    _frame,
    _has_vm,
    _INIT,
    _SHUTDOWN,
    _EXIT,
    _parity,
    _run,
)


# ---------------------------------------------------------------------------
# #124: commas are required between items
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("say(1 2)\n", "Expected ',' or ')', got '2'"),
        ('say(1 "a")\n', "Expected ',' or ')'"),
        ("xs: list = [1 2 3]\n", "Expected ',' or ']', got '2'"),
        ('h: hash = {"a": 1 "b": 2}\n', "Expected ',' or '}', got 'b'"),
        ("say(1_000_000)\n", "Expected ',' or ')', got '_000_000'"),
        ("fn f(a: int b: int) -> int { return a }\n", "Expected ',' or ')', got 'b'"),
        ("class P { new { x: int = 0 } }\nsay(P {x: 1 y: 2})\n", "Expected ',' or '}'"),
    ],
)
def test_missing_comma_is_a_syntax_error(source: str, expected: str) -> None:
    result = run_echo(source)
    assert result.exit_code == 1
    assert expected in result.output


def test_trailing_commas_and_multiline_literals_still_parse() -> None:
    source = """
xs: list = [
    1,
    2,
]
h: hash = {"a": 1,}
fn f(a: int, b: int,) -> int { return a + b }
say(f(1, 2,), xs, h)
"""
    result = run_echo(source)
    assert result.exit_code == 0
    assert result.lines == ['3 [1, 2] {"a": 1}']


# ---------------------------------------------------------------------------
# #126: builtins reject extra arguments
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "source",
    [
        "xs: list = [1]\nxs.push(2, 3)\n",
        "say(rangeList(0, 10, 0))\n",
        'say("a-b-c".split("-", 1))\n',
        'say(asInt("5", 10))\n',
        'say(length("abc", "zzz"))\n',
        "say(type(1, 2))\n",
    ],
)
def test_extra_builtin_arguments_are_rejected(source: str) -> None:
    result = run_echo(source)
    assert result.exit_code == 1
    assert "E2604" in result.output
    assert "expected at most" in result.output


def test_extra_argument_on_untyped_receiver_fails_at_runtime_on_every_runtime() -> None:
    source = "d: dynamic = [1]\nsay(1)\nd.push(2, 3)\nsay(d)\n"
    python = _run(source, "python")
    assert python[0] == 1
    assert "E2604" in python[1]
    assert python[1].startswith("1\n")
    assert _run(source, "auto") == python


def test_documented_builtin_forms_keep_working() -> None:
    source = """
xs: list = [3, 1, 2]
xs.order(fn(a: int, b: int) -> int => a - b)
say(xs, xs.slice(0, 1), "abc".padStart(5, "-"))
h: hash = {}
h.ensure("a", 1)
say(h)
say(xs.pull(), xs.pull(0))
say(asIntOr("x", 7), min(1, 2), max(1, 2))
say(format("{} {}", 1, 2), pathJoin("a", "b", "c"))
"""
    result = run_echo(source)
    assert result.exit_code == 0, result.output


# ---------------------------------------------------------------------------
# #127: Echo type names in runtime diagnostics
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("d: dynamic = {}\nsay(d + 1)\n", "Cannot add hash and int"),
        ("d: dynamic = null\nsay(d + 1)\n", "Cannot add null and int"),
        ("d: dynamic = null\nsay(d < 1)\n", "Cannot compare null and int"),
        ("d: dynamic = null\nsay(-d)\n", "got null"),
        ("class P { new { x: int = 0 } }\nd: dynamic = P {}\nsay(d + 1)\n", "Cannot add P and int"),
        ("d: dynamic = fn(a: int) -> int => a\nsay(d + 1)\n", "Cannot add fn and int"),
        ("d: dynamic = length\nsay(d < 1)\n", "Cannot compare fn and int"),
        ("fn f() -> int { }\nsay(f())\n", "got null"),
    ],
)
def test_type_errors_name_echo_types(source: str, expected: str) -> None:
    result = run_echo(source)
    assert result.exit_code == 1
    assert expected in result.output
    for leak in ("NoneType", "dict", "ClassInstance", "EchoFunction", "EchoBuiltin"):
        assert leak not in result.output


# ---------------------------------------------------------------------------
# #132: float formatting follows Python repr on both runtimes
# ---------------------------------------------------------------------------


def test_float_formatting_matches_across_runtimes() -> None:
    source = """
say(1.5e20)
say(1e-7)
say(100000000000000000.0)
say(asString(1e21))
say(1e15)
say(0.0001)
say(0.00001)
say(2.0)
say(0.30000000000000004)
say([1.0, 2.5, -1.5e-10])
say("${1e22} ${-0.0}")
"""
    code, output = _parity(source)
    assert code == 0
    assert output.splitlines() == [
        "1.5e+20",
        "1e-07",
        "1e+17",
        "1e+21",
        "1000000000000000.0",
        "0.0001",
        "1e-05",
        "2.0",
        "0.30000000000000004",
        "[1.0, 2.5, -1.5e-10]",
        "1e+22 -0.0",
    ]


# ---------------------------------------------------------------------------
# #133: rangeList is capped and earlier output survives
# ---------------------------------------------------------------------------


def test_range_list_beyond_the_cap_is_an_echo_error() -> None:
    source = 'say("start")\nxs: list = rangeList(0, 1000000000000)\nsay(length(xs))\n'
    code, output = _run(source, "python")
    assert code == 1
    assert output.startswith("start\n")
    assert "E2843" in output
    assert "limit 10000000" in output
    assert _run(source, "auto") == (code, output)


def test_range_list_inclusive_and_range_value_share_the_cap() -> None:
    assert "E2843" in run_echo("say(rangeListInclusive(0, 10000000))\n").output
    assert "E2702" in run_echo("r: dynamic = 0...20000000\nsay(r)\n").output


def test_range_list_below_the_cap_still_works() -> None:
    result = run_echo("say(length(rangeList(0, 100000)))\n")
    assert result.lines == ["100000"]


# ---------------------------------------------------------------------------
# #134: base64Decode diagnostics
# ---------------------------------------------------------------------------


def _parity_file(tmp_path, source: str) -> tuple[int, str]:
    path = tmp_path / "prog.echo"
    path.write_text(source)
    results = []
    runtimes = ["python", "native"] if _has_vm() else ["python"]
    for runtime in runtimes:
        out = io.StringIO()
        with redirect_stdout(out):
            code = run_file(str(path), plain=True, host=Host(require_std=True), runtime=runtime)
        results.append((code, out.getvalue().split("Stack:")[0].rstrip().replace(str(path), "<file>")))
    assert all(result == results[0] for result in results), results
    return results[0]


def test_base64_decode_non_utf8_payload_has_echo_wording_on_both_runtimes(tmp_path) -> None:
    source = 'import base64Decode from "std/base64"\nsay(base64Decode("/w=="))\n'
    code, output = _parity_file(tmp_path, source)
    assert code == 1
    assert "E2854" in output
    assert "base64Decode() result is not valid UTF-8 text (byte 0xFF at offset 0)" in output
    assert "codec" not in output
    assert "EchoRuntimeError" not in output


def test_base64_decode_invalid_input_has_echo_wording_on_both_runtimes(tmp_path) -> None:
    source = 'import base64Decode from "std/base64"\nsay(base64Decode("!!!"))\n'
    code, output = _parity_file(tmp_path, source)
    assert code == 1
    assert "base64Decode() input is not valid base64" in output
    assert "binascii" not in output


# ---------------------------------------------------------------------------
# #136: assignments inside a type guard use the declared union
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('x: int | str = 1\nif type(x) == "int" {\n    x = "s"\n}\nsay(x)\n', "s"),
        ('x: int | str = 1\nif type(x) == "str" { say("s") } else { x = "s" }\nsay(x)\n', "s"),
        (
            'fn f(v: int | str) -> str {\n  if type(v) == "int" { v = "was int" }\n  return asString(v)\n}\nsay(f(1))\n',
            "was int",
        ),
        # Narrowing follows the assigned value afterwards.
        ('x: int | str = 1\nif type(x) == "int" {\n    x = 5\n    y: int = x\n    say(y + 1)\n}\n', "6"),
    ],
)
def test_assigning_another_union_member_inside_a_type_guard(source: str, expected: str) -> None:
    code, output = _parity(source)
    assert (code, output) == (0, expected)


@pytest.mark.parametrize(
    "source",
    [
        'x: int | str = 1\nif type(x) == "int" {\n    x = "s"\n    y: int = x\n}\n',
        'x: int | str = 1\nif type(x) == "int" {\n    x = true\n}\n',
    ],
)
def test_type_guard_still_rejects_values_outside_the_union(source: str) -> None:
    result = run_echo(source)
    assert result.exit_code == 1
    assert "E2001" in result.output


# ---------------------------------------------------------------------------
# #137: module specifiers are case-sensitive on every filesystem
# ---------------------------------------------------------------------------


def test_import_with_the_wrong_case_is_rejected(tmp_path) -> None:
    (tmp_path / "data.echo").write_text(
        'export counter: int = 0;\nexport fn bump() { use mut counter; counter += 1 }\n'
        'export fn get() -> int { return counter }\nsay("data loaded");\n'
    )
    app = tmp_path / "app.echo"
    app.write_text('import get from "data";\nimport bump from "DATA";\nbump();\nsay(get());\n')
    result = run_echo_file(app)
    assert result.exit_code == 1
    assert "E3002" in result.output
    assert "data.echo" in result.output
    assert result.output.count("data loaded") == 0


def test_import_with_the_right_case_loads_once(tmp_path) -> None:
    (tmp_path / "data.echo").write_text(
        'export counter: int = 0;\nexport fn bump() { use mut counter; counter += 1 }\n'
        'export fn get() -> int { return counter }\nsay("data loaded");\n'
    )
    app = tmp_path / "app.echo"
    app.write_text('import get from "data";\nimport bump from "data";\nbump();\nsay(get());\n')
    result = run_echo_file(app)
    assert result.exit_code == 0
    assert result.lines == ["data loaded", "1"]


def test_import_directory_case_is_checked_too(tmp_path) -> None:
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "util.echo").write_text("export fn one() -> int { return 1 }\n")
    app = tmp_path / "app.echo"
    app.write_text('import one from "LIB/util";\nsay(one());\n')
    result = run_echo_file(app)
    assert result.exit_code == 1
    assert "E3002" in result.output


# ---------------------------------------------------------------------------
# #139: LSP columns are UTF-16 code units
# ---------------------------------------------------------------------------

_EMOJI_SOURCE = 'fn add(a: int) -> int { return a }\nx: str = "😀😀😀😀😀😀"; say(add(1));\n'
_URI = "file:///emoji.echo"


def test_utf16_conversions() -> None:
    row = 'x: str = "😀😀"; y'
    assert utf16_to_codepoint(row, 0) == 0
    assert utf16_to_codepoint(row, 11) == 11  # before the first emoji
    assert utf16_to_codepoint(row, 13) == 12  # between the emoji
    assert utf16_to_codepoint(row, 15) == 13  # after both
    assert codepoint_to_utf16(row, 13) == 15
    assert codepoint_to_utf16("abc", 2) == 2
    # Columns past the end of the line stay past the end.
    assert utf16_to_codepoint("ab", 5) == 5
    assert codepoint_to_utf16("ab", 5) == 5


def _request(request_id: int, method: str, line: int, character: int) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": method,
        "params": {"textDocument": {"uri": _URI}, "position": {"line": line, "character": character}},
    }


def _open(text: str) -> dict:
    return {
        "jsonrpc": "2.0",
        "method": "textDocument/didOpen",
        "params": {"textDocument": {"uri": _URI, "languageId": "echo", "version": 1, "text": text}},
    }


def test_hover_and_definition_use_utf16_columns() -> None:
    line = _EMOJI_SOURCE.split("\n")[1]
    say_utf16 = len(line[: line.index("say")].encode("utf-16-le")) // 2
    add_utf16 = len(line[: line.index("add(1)")].encode("utf-16-le")) // 2
    messages, _ = _drive(
        [
            _frame(_INIT),
            _frame(_open(_EMOJI_SOURCE)),
            _frame(_request(10, "textDocument/hover", 1, say_utf16)),
            _frame(_request(11, "textDocument/definition", 1, add_utf16)),
            _frame(_SHUTDOWN),
            _frame(_EXIT),
        ]
    )
    hover = next(m for m in messages if m.get("id") == 10)["result"]
    assert hover is not None
    assert "say" in hover["contents"]["value"]
    definition = next(m for m in messages if m.get("id") == 11)["result"]
    assert len(definition) == 1
    assert definition[0]["range"]["start"]["line"] == 0


def test_diagnostics_are_reported_in_utf16_columns() -> None:
    source = 's: str = "😀😀"; x: int = "bad";\n'
    messages, _ = _drive([_frame(_INIT), _frame(_open(source)), _frame(_SHUTDOWN), _frame(_EXIT)])
    published = next(m for m in messages if m.get("method") == "textDocument/publishDiagnostics")
    diagnostics = published["params"]["diagnostics"]
    assert diagnostics
    row = source.rstrip("\n")
    expected = len(row[: row.index("x: int")].encode("utf-16-le")) // 2
    assert diagnostics[0]["range"]["start"]["character"] == expected


# ---------------------------------------------------------------------------
# #141: unknown string escapes are lex errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "escape"),
    [
        ('say("\\u00e9")\n', "\\u"),
        ('say("\\x41")\n', "\\x"),
        ('say("\\q")\n', "\\q"),
        ("say('a\\0b')\n", "\\0"),
        ('say("""line\\z""")\n', "\\z"),
        ('say("${1} \\w")\n', "\\w"),
    ],
)
def test_unknown_escape_is_a_lex_error(source: str, escape: str) -> None:
    result = run_echo(source)
    assert result.exit_code == 1
    assert "E0002" in result.output
    assert f"Unknown escape sequence '{escape}'" in result.output


def test_documented_escapes_still_work() -> None:
    result = run_echo('say("a\\tb\\\\c\\"d\\\'e")\nx: int = 1\nsay("\\${x} ${x}")\nsay("p\\nq")\n')
    assert result.exit_code == 0
    assert result.lines == ["a\tb\\c\"d'e", "${x} 1", "p", "q"]


def test_regex_patterns_with_doubled_backslashes_are_unaffected() -> None:
    result = run_echo('say(regexMatch("a1", "\\\\w\\\\d"))\n')
    assert result.exit_code == 0, result.output


# ---------------------------------------------------------------------------
# #142: foreach iterates a snapshot
# ---------------------------------------------------------------------------

FOREACH_PROGRAMS = {
    "push_while_iterating": (
        "xs: list = [1, 2, 3]\nforeach v: int in xs { xs.push(v) }\nsay(xs)\n",
        "[1, 2, 3, 1, 2, 3]",
    ),
    "take_while_iterating": (
        'h: hash = {"a": 1, "b": 2}\nforeach k: str in h { h.take(k) }\nsay(h)\n',
        "{}",
    ),
    "pull_while_iterating": (
        "xs: list = [1, 2, 3]\nforeach v: int in xs { xs.pull(0) }\nsay(xs)\n",
        "[]",
    ),
    "empty_while_iterating": (
        "xs: list = [1, 2, 3]\nn: int = 0\nforeach v: int in xs { xs.empty(); n += 1 }\nsay(n)\nsay(xs)\n",
        "3\n[]",
    ),
    "add_keys_while_iterating": (
        'h: hash = {"a": 1}\nn: int = 0\nforeach k: str in h { h.ensure(k + "x", 1); n += 1 }\nsay(n)\nsay(h)\n',
        '1\n{"a": 1, "ax": 1}',
    ),
    "assign_items_while_iterating": (
        "xs: list = [1, 2, 3]\nforeach v: int in xs { xs[0] = 9; say(v) }\nsay(xs)\n",
        "1\n2\n3\n[9, 2, 3]",
    ),
}


@pytest.mark.parametrize("case_id", sorted(FOREACH_PROGRAMS))
def test_foreach_iterates_a_snapshot(case_id: str) -> None:
    source, expected = FOREACH_PROGRAMS[case_id]
    assert _parity(source) == (0, expected)


def test_foreach_over_a_non_collection_fails_the_same_way_on_both_runtimes() -> None:
    code, output = _parity("foreach v: int in 5 { say(v) }\n")
    assert code == 1
    assert "E2703" in output
    assert "foreach iterable must be a list or hash, got int" in output


def test_native_runtime_is_available_for_parity_checks() -> None:
    if not _has_vm():
        pytest.skip("echo_vm extension not built; parity runs python only")
