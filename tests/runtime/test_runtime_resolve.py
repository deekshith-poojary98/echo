"""Default runtime resolution (auto → native when available)."""

from __future__ import annotations

from io import StringIO
from contextlib import redirect_stdout

from echo.cli.main import run_file, run_source
from echo.errors import EchoRuntimeError
from echo.runtime.host import Host
from echo.runtime.native import native_available, resolve_runtime


def test_resolve_explicit():
    assert resolve_runtime("python") == "python"
    assert resolve_runtime("native") == "native"


def test_resolve_auto_matches_availability():
    expected = "native" if native_available() else "python"
    assert resolve_runtime("auto") == expected
    assert resolve_runtime(None) == expected


def test_auto_does_not_rerun_python_after_native_runtime_error(monkeypatch):
    """Native host I/O must not be replayed when auto falls through.

    mkdir then fail used to create the directory on native, raise E3902, then
    re-run on Python which reported 'directory already exists' instead of fail.
    """

    def fake_run_native_source(*_args, **_kwargs):
        raise EchoRuntimeError("native boom", code="E3902")

    monkeypatch.setattr("echo.runtime.native.run_native_source", fake_run_native_source)
    monkeypatch.setattr("echo.runtime.native.resolve_runtime", lambda _requested: "native")

    buf = StringIO()
    with redirect_stdout(buf):
        code = run_source(
            'say("python-should-not-run");\n',
            filename="<auto-fallback>",
            plain=True,
            host=Host(require_std=True),
            runtime="auto",
        )
    output = buf.getvalue()
    assert code == 1
    assert "native boom" in output
    assert "python-should-not-run" not in output


def test_auto_file_does_not_rerun_python_after_native_runtime_error(tmp_path, monkeypatch):
    path = tmp_path / "app.echo"
    path.write_text('say("python-should-not-run");\n', encoding="utf-8")

    def fake_run_native_source(*_args, **_kwargs):
        raise EchoRuntimeError("native boom", code="E3902")

    monkeypatch.setattr("echo.runtime.native.run_native_source", fake_run_native_source)
    monkeypatch.setattr("echo.runtime.native.resolve_runtime", lambda _requested: "native")

    buf = StringIO()
    with redirect_stdout(buf):
        code = run_file(
            str(path),
            plain=True,
            host=Host(require_std=True),
            runtime="auto",
        )
    output = buf.getvalue()
    assert code == 1
    assert "native boom" in output
    assert "python-should-not-run" not in output


def test_auto_still_falls_back_on_native_compile_error(monkeypatch):
    from echo.runtime.compiler import NativeCompileError

    def fake_run_native_source(*_args, **_kwargs):
        raise NativeCompileError("interfaces are not supported on native runtime")

    monkeypatch.setattr("echo.runtime.native.run_native_source", fake_run_native_source)
    monkeypatch.setattr("echo.runtime.native.resolve_runtime", lambda _requested: "native")

    buf = StringIO()
    with redirect_stdout(buf):
        code = run_source(
            'say("python-ran");\n',
            filename="<auto-compile-gap>",
            plain=True,
            host=Host(require_std=True),
            runtime="auto",
        )
    assert code == 0
    assert "python-ran" in buf.getvalue()


def test_class_length_field_compiles_on_native():
    """`length` is both a builtin and a common field name; field reads must compile."""
    from echo.frontend.lexer import Lexer
    from echo.frontend.parser import Parser
    from echo.runtime.compiler import compile_program
    from echo.semantics.analyzer import SemanticAnalyzer

    source = """
class Rect {
  new { width: int; length: int; }
}
r: Rect = Rect { width: 3, length: 4 };
say(r.length);
"""
    host = Host(require_std=True)
    tokens = Lexer().tokenize(source, filename="<length-field>")
    program = Parser(tokens).parse()
    SemanticAnalyzer().analyze(
        program, scope=SemanticAnalyzer.prelude_scope(program.location, host)
    )
    compile_program(program)
