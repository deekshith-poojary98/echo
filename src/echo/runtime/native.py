"""Bridge to the Rust echo_vm extension (optional)."""

from __future__ import annotations

from echo.errors import EchoError, EchoRuntimeError
from echo.frontend.ast.nodes import Program
from echo.frontend.lexer import Lexer
from echo.frontend.parser import Parser
from pathlib import Path

from echo.runtime.compiler import NativeCompileError, compile_program
from echo.runtime.host import Host
from echo.runtime.linker import compile_and_link
from echo.runtime.host_bridge import ECHO_EXIT_MARKER, make_host_call
from echo.semantics.analyzer import SemanticAnalyzer


class NativeRuntimeUnavailable(EchoError):
    def __init__(self, detail: str) -> None:
        super().__init__(
            f"native runtime unavailable: {detail}",
            help_text="Install echo-vm (`pip install echo-vm` / maturin develop) or use --runtime python.",
            code="E3900",
        )


def native_available() -> bool:
    """True when the optional echo_vm extension can be imported."""
    try:
        import echo_vm  # noqa: F401
    except ImportError:
        return False
    return True


def _load_echo_vm():
    try:
        import echo_vm  # type: ignore
    except ImportError as exc:
        raise NativeRuntimeUnavailable(str(exc)) from exc
    return echo_vm


def resolve_runtime(requested: str | None = None) -> str:
    """Resolve CLI/runtime preference to ``native`` or ``python``.

    ``None`` / ``\"auto\"`` prefers native when ``echo_vm`` is installed.
    """
    if requested in (None, "auto"):
        return "native" if native_available() else "python"
    if requested in ("native", "python"):
        return requested
    raise ValueError(f"unknown runtime {requested!r}")


def compile_source(source: str, filename: str = "<input>", *, host: Host | None = None) -> bytes:
    host = host or Host()
    tokens = Lexer().tokenize(source, filename=filename)
    program = Parser(tokens).parse()
    SemanticAnalyzer(language_level=host.language_level).analyze(
        program,
        scope=SemanticAnalyzer.prelude_scope(program.location, host),
    )
    return compile_program(program)


def run_native_source(
    source: str,
    filename: str = "<input>",
    *,
    host: Host | None = None,
    capture: bool = False,
) -> tuple[int, str]:
    """Compile and execute on the Rust VM. Returns (exit_code, captured_stdout)."""
    effective_host = host if host is not None else Host()
    chunk = compile_source(source, filename, host=effective_host)
    echo_vm = _load_echo_vm()
    try:
        # Always quiet in Rust so say() goes through Python stdout (redirect_stdout works).
        code, output = echo_vm.execute(
            chunk,
            quiet=True,
            host_call=make_host_call(effective_host, filename),
            on_say=None if capture else _emit_native_stdout,
        )
    except RuntimeError as exc:
        exit_code = _echo_exit_code(str(exc))
        if exit_code is not None:
            return exit_code, ""
        raise _native_runtime_error(str(exc), filename, source) from exc
    text = str(output)
    if not capture and text and False:
        _emit_native_stdout(text)
    return int(code), text


def run_native_path(
    path: str | Path,
    *,
    host: Host | None = None,
    capture: bool = False,
) -> tuple[int, str]:
    """Compile and execute a multi-module Echo program on the Rust VM."""
    effective_host = host if host is not None else Host()
    chunk = compile_and_link(path, host=effective_host)
    echo_vm = _load_echo_vm()
    try:
        code, output = echo_vm.execute(
            chunk,
            quiet=True,
            host_call=make_host_call(effective_host, str(path)),
            on_say=None if capture else _emit_native_stdout,
        )
    except RuntimeError as exc:
        exit_code = _echo_exit_code(str(exc))
        if exit_code is not None:
            return exit_code, ""
        source = ""
        try:
            source = Path(path).read_text(encoding="utf-8")
        except OSError:
            source = ""
        raise _native_runtime_error(str(exc), str(path), source) from exc
    text = str(output)
    return int(code), text


def _emit_native_stdout(text: str) -> None:
    """Write VM captured output through Python stdout (honors redirect_stdout).

    Matches ``echo_print`` surrogate handling so UTF-8 stdouts never leak
    ``UnicodeEncodeError`` for env / path values.
    """
    import sys

    stream = sys.stdout
    try:
        # Prefer print() like the tree-walker so TextIOWrapper strict UTF-8
        # raises and we can backslash-escape unpaired surrogates.
        if text.endswith("\n"):
            print(text[:-1], file=stream)
        else:
            print(text, file=stream, end="")
        stream.flush()
    except UnicodeEncodeError:
        encoding = getattr(stream, "encoding", None) or "utf-8"
        safe = text.encode(encoding, errors="backslashreplace").decode(encoding, errors="replace")
        if safe.endswith("\n"):
            print(safe[:-1], file=stream)
        else:
            print(safe, file=stream, end="")
        stream.flush()


def run_native_program(program: Program, *, host: Host | None = None) -> tuple[int, str]:
    effective_host = host if host is not None else Host()
    chunk = compile_program(program)
    echo_vm = _load_echo_vm()
    try:
        host_call = make_host_call(effective_host)
        code, output = echo_vm.execute(chunk, host_call=host_call)
    except RuntimeError as exc:
        exit_code = _echo_exit_code(str(exc))
        if exit_code is not None:
            return exit_code, ""
        raise EchoRuntimeError(str(exc), code="E3902") from exc
    return int(code), str(output)


def _native_runtime_error(message: str, filename: str, source: str = "") -> EchoRuntimeError:
    """Map a VM failure onto an Echo diagnostic with file and line."""
    from echo.errors import SourceLocation
    import re

    text = message
    if text.startswith("host call failed: "):
        text = text[len("host call failed: ") :]
    line = 0
    match = re.search(r" \(line (\d+)\)$", text)
    if match:
        line = int(match.group(1))
        text = text[: match.start()]
    code = "E3902"
    lowered = text.lower()
    if "not found in hash" in lowered:
        code = "E2711"
    elif "by 0" in lowered:
        code = "E2702"
    elif "index out of range" in lowered:
        code = "E2715"
    elif "modulo by zero" in lowered or "remainder by zero" in lowered:
        code = "E2103"
    elif "division by zero" in lowered or "divide by zero" in lowered:
        code = "E2102"
        if text.strip().lower() == "division by zero":
            text = "integer division by zero"
    elif "nested too deeply" in lowered or "stack overflow" in lowered or "call stack" in lowered:
        code = "E2797"
        text = "Call stack nested too deeply"
    elif "not defined" in lowered:
        code = "E1002"
    column = _native_column(source, line, code)
    location = SourceLocation(line or 1, column, filename) if line or filename else None
    return EchoRuntimeError(text, location, code=code)


def _native_column(source: str, line: int, code: str) -> int:
    if not source or line < 1:
        return 1
    lines = source.splitlines()
    if line > len(lines):
        return 1
    text = lines[line - 1]
    marker = {"E2102": "/", "E2103": "%", "E2711": "[", "E2715": "["}.get(code)
    if marker:
        found = text.find(marker)
        if found >= 0:
            return found + 1
    stripped = len(text) - len(text.lstrip())
    return stripped + 1 if text.strip() else 1


def _echo_exit_code(message: str) -> int | None:
    """Recover exit() from a host-call error if the VM did not map it itself."""
    idx = message.find(ECHO_EXIT_MARKER)
    if idx < 0:
        return None
    rest = message[idx + len(ECHO_EXIT_MARKER) :]
    token = []
    if rest.startswith("-"):
        token.append("-")
        rest = rest[1:]
    for char in rest:
        if char.isdigit():
            token.append(char)
        else:
            break
    if not token or token == ["-"]:
        return None
    try:
        return int("".join(token))
    except ValueError:
        return None


__all__ = [
    "NativeCompileError",
    "NativeRuntimeUnavailable",
    "compile_source",
    "native_available",
    "resolve_runtime",
    "run_native_path",
    "run_native_program",
    "run_native_source",
]
