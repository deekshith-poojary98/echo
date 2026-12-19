"""In-process Echo execution with captured stdout/stderr for the IDE."""

from __future__ import annotations

import contextlib
import io
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from echo.errors import EchoError, EchoExit, format_diagnostic
from echo.frontend.ast.nodes import ImportDeclaration, Program
from echo.frontend.lexer import Lexer
from echo.frontend.parser import Parser
from echo.modules.loader import ModuleLoader
from echo.runtime.host import Host
from echo.runtime.interpreter import Interpreter
from echo.semantics.analyzer import SemanticAnalyzer


@dataclass(frozen=True)
class RunResult:
    exit_code: int
    stdout: str = ""
    stderr: str = ""

    @property
    def output(self) -> str:
        return self.stdout + self.stderr


def _has_imports(program: Program) -> bool:
    return any(isinstance(statement, ImportDeclaration) for statement in program.statements)


@contextlib.contextmanager
def _redirect_stdin(stream: TextIO) -> Iterator[None]:
    # contextlib has redirect_stdout/redirect_stderr but no redirect_stdin.
    previous = sys.stdin
    sys.stdin = stream
    try:
        yield
    finally:
        sys.stdin = previous


class _StreamingBuffer(io.StringIO):
    """StringIO that also forwards every write to a callback as it happens."""

    def __init__(self, callback: Callable[[str], None] | None) -> None:
        super().__init__()
        self._callback = callback

    def write(self, text: str) -> int:
        written = super().write(text)
        if self._callback is not None and text:
            self._callback(text)
        return written


def run_source(
    source: str,
    *,
    filename: str = "<ide>",
    path: Path | None = None,
    host: Host | None = None,
    stdin: TextIO | None = None,
    on_stdout: Callable[[str], None] | None = None,
    on_stderr: Callable[[str], None] | None = None,
) -> RunResult:
    """Execute Echo source and return captured stdout/stderr plus exit code.

    ``stdin`` feeds ``ask()`` / ``readLine()``. Without it, input reports
    end-of-file instead of blocking on the terminal that launched the IDE.
    ``on_stdout`` / ``on_stderr`` receive output as it is produced, so a GUI can
    show prompts and progress before the program finishes.
    """
    host = host or Host()
    stdout = _StreamingBuffer(on_stdout)
    stderr = _StreamingBuffer(on_stderr)
    interpreter = Interpreter(host=host)
    exit_code = 0

    with (
        contextlib.redirect_stdout(stdout),
        contextlib.redirect_stderr(stderr),
        _redirect_stdin(stdin if stdin is not None else io.StringIO()),
    ):
        try:
            tokens = Lexer().tokenize(source, filename=filename)
            program = Parser(tokens).parse()
            if _has_imports(program):
                if path is None or not path.is_file():
                    raise EchoError(
                        "This program uses import. Save the file first, then Run.",
                        code="E3002",
                    )
                # Disk must match the buffer for ModuleLoader; caller should save first.
                ModuleLoader().load(path, host=host, interpreter=interpreter)
            else:
                SemanticAnalyzer().analyze(
                    program,
                    scope=SemanticAnalyzer.prelude_scope(program.location, host),
                )
                interpreter.execute(program)
        except EchoExit as exc:
            exit_code = exc.code
        except EchoError as exc:
            exit_code = 1
            help_text = exc.help_text
            exc.help_text = None
            message = format_diagnostic(exc, source)
            exc.help_text = help_text
            print(message, file=stderr)
            if help_text:
                print(f"Hint: {help_text}", file=stderr)

    return RunResult(exit_code=exit_code, stdout=stdout.getvalue(), stderr=stderr.getvalue())
