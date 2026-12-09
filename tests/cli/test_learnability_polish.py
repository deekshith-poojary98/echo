"""Diagnostics and REPL polish from the learnability roadmap (N1–N5)."""

from contextlib import redirect_stdout
from io import StringIO

from echo.cli.main import _run_repl_snippet, main
from echo.errors import ParseError, SourceLocation
from echo.frontend.lexer import Lexer
from echo.frontend.parser import Parser
from echo.modules.loader import ModuleLoader
from echo.runtime.context import Environment
from echo.runtime.host import Host
from echo.runtime.interpreter import Interpreter
from echo.semantics.analyzer import SemanticAnalyzer
from helpers import ExecutionResult, assert_no_python_leak, run_echo


def _run_main(argv: list[str]) -> tuple[int, str]:
    stdout = StringIO()
    with redirect_stdout(stdout):
        code = main(argv)
    return code, stdout.getvalue()


def test_if_single_equals_hint_suggests_comparison():
    try:
        Parser(Lexer().tokenize("if x = 3 { say(x); }")).parse()
    except ParseError as exc:
        assert "Expected {, got '='" in exc.message
        assert exc.help_text is not None
        assert "==" in exc.help_text
        return
    raise AssertionError("expected ParseError")


def test_index_compound_assignment_hint_is_specific():
    try:
        Parser(Lexer().tokenize('a: hash = {};\na["k"] += 1;\n')).parse()
    except ParseError as exc:
        assert "Expected ;, got '+='" in exc.message
        assert exc.help_text is not None
        assert "index" in exc.help_text.lower() or "a[i]" in exc.help_text
        return
    raise AssertionError("expected ParseError")


def test_unclosed_brace_points_at_opener():
    try:
        Parser(Lexer().tokenize("fn f() -> void {\n  say(1);\n")).parse()
    except ParseError as exc:
        assert "was never closed" in exc.message
        assert exc.location is not None
        assert exc.location.line == 1
        return
    raise AssertionError("expected ParseError")


def test_check_catches_argument_type_mismatch(tmp_path):
    path = tmp_path / "bad.echo"
    path.write_text(
        'fn add(a: int, b: int) -> int { return a + b; }\nsay(add(1, "2"));\n',
        encoding="utf-8",
    )
    code, output = _run_main(["check", str(path), "--plain"])
    result = ExecutionResult(code, output)
    assert code == 1
    assert_no_python_leak(result)
    assert "Semantic Error" in output
    assert "str" in output and "int" in output


def test_check_catches_missing_use_mut(tmp_path):
    path = tmp_path / "bad.echo"
    path.write_text(
        "count: int = 0;\nfn bump() -> void {\n  count = count + 1;\n}\n",
        encoding="utf-8",
    )
    code, output = _run_main(["check", str(path), "--plain"])
    result = ExecutionResult(code, output)
    assert code == 1
    assert_no_python_leak(result)
    assert "use mut" in output
    assert "E2003" in output


def test_undefined_name_suggests_close_match():
    result = run_echo("count: int = 1;\nsay(cuont);\n")
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "Did you mean 'count'?" in result.output


def test_unknown_method_suggests_close_match():
    result = run_echo("xs: list = [];\nxs.pussh(1);\n")
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "Did you mean 'push'?" in result.output


def test_unexpected_kwarg_suggests_close_match():
    result = run_echo(
        'fn greet(name: str) -> void { say(name); }\ngreet(naem: "Echo");\n'
    )
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "unexpected keyword argument 'naem'" in result.output
    assert "Did you mean 'name'?" in result.output


def test_builtin_unexpected_kwarg_suggests_close_match():
    result = run_echo('say(split(vaalue: "a,b", separator: ","));\n')
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "unexpected keyword argument 'vaalue'" in result.output
    assert "Did you mean 'value'?" in result.output


def test_repl_auto_prints_bare_expression_and_optional_semicolon():
    interpreter = Interpreter(host=Host(require_std=False))
    env = Environment()
    scope = SemanticAnalyzer.prelude_scope(SourceLocation(1, 1, "<repl>"), Host(require_std=False))
    loader = ModuleLoader()
    stdout = StringIO()
    with redirect_stdout(stdout):
        scope = _run_repl_snippet("1 + 2", interpreter, env, scope, loader)
        _run_repl_snippet('say("hi");', interpreter, env, scope, loader)
    text = stdout.getvalue()
    assert "3" in text
    assert "hi" in text
