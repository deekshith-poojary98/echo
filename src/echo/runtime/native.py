"""Bridge to the Rust echo_vm extension (optional)."""

from __future__ import annotations

from echo.errors import (
    ArgumentError,
    EchoError,
    EchoIndexError,
    EchoNameError,
    EchoRuntimeError,
    EchoTypeError,
    MutationError,
    SourceLocation,
)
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


# Bytecode chunk version emitted by the compiler (see bytecode.VERSION).
_REQUIRED_CHUNK_VERSION = 3


def _load_echo_vm():
    try:
        import echo_vm  # type: ignore
    except ImportError as exc:
        raise NativeRuntimeUnavailable(str(exc)) from exc
    if _REQUIRED_CHUNK_VERSION not in getattr(echo_vm, "CHUNK_VERSIONS", (1,)):
        version = getattr(echo_vm, "__version__", "unknown")
        raise NativeRuntimeUnavailable(
            f"echo-vm {version} cannot run bytecode chunk v{_REQUIRED_CHUNK_VERSION}; "
            "install the echo-vm release that matches echolang"
        )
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
    return compile_program(program, require_std=host.require_std)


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
    host_call = make_host_call(effective_host, filename)
    try:
        # Always quiet in Rust so say() goes through Python stdout (redirect_stdout works).
        code, output = echo_vm.execute(
            chunk,
            quiet=True,
            host_call=host_call,
            on_say=None if capture else _emit_native_stdout,
        )
    except RuntimeError as exc:
        return _native_failure(exc, host_call, filename, source)
    return int(code), str(output)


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
    host_call = make_host_call(effective_host, str(path))
    try:
        code, output = echo_vm.execute(
            chunk,
            quiet=True,
            host_call=host_call,
            on_say=None if capture else _emit_native_stdout,
        )
    except RuntimeError as exc:
        try:
            source = Path(path).read_text(encoding="utf-8")
        except OSError:
            source = ""
        return _native_failure(exc, host_call, str(path), source)
    return int(code), str(output)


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
    chunk = compile_program(program, require_std=effective_host.require_std)
    echo_vm = _load_echo_vm()
    host_call = make_host_call(effective_host)
    try:
        code, output = echo_vm.execute(chunk, host_call=host_call)
    except RuntimeError as exc:
        filename = program.location.filename if program.location else None
        return _native_failure(exc, host_call, filename or "<input>", "")
    return int(code), str(output)


_ERROR_CLASSES: dict[str, type[EchoRuntimeError]] = {
    **dict.fromkeys(("E2713", "E2715"), EchoIndexError),
    **dict.fromkeys(
        (
            "E2001",
            "E2108",
            "E2206",
            "E2207",
            "E2401",
            "E2703",
            "E2704",
            "E2705",
            "E2706",
            "E2710",
            "E2712",
            "E2714",
            "E2716",
            "E3206",
            "E3207",
            "E3208",
        ),
        EchoTypeError,
    ),
    **dict.fromkeys(("E2202", "E2205", "E2707"), ArgumentError),
    "E2002": EchoNameError,
    "E3203": MutationError,
}


# Hints the Python runtime attaches to errors that the VM raises on its own.
_HELP_TEXT = {
    "E3203": "This value was bound with const. Reading is allowed; in-place mutation is not.",
}


def _native_failure(exc: RuntimeError, host_call, filename: str, source: str) -> tuple[int, str]:
    """Turn a VM error into exit(), the host's own Echo error, or a mapped Echo diagnostic."""
    args = exc.args
    display = str(args[0]) if args else str(exc)
    exit_code = _echo_exit_code(display)
    if exit_code is not None:
        return exit_code, ""
    host_error = getattr(host_call, "last_error", None)
    host_call.last_error = None
    if host_error is not None and display.startswith("host call failed"):
        raise host_error from exc
    if len(args) >= 5:
        message, line, column, code = str(args[1]), int(args[2]), int(args[3]), args[4]
    else:
        message, line, column, code = _parse_legacy_message(display)
    raise _native_runtime_error(message, filename, source, line, column, code) from exc


def _parse_legacy_message(text: str) -> tuple[str, int, int, str | None]:
    import re

    if text.startswith("host call failed: "):
        text = text[len("host call failed: ") :]
    line = 0
    match = re.search(r" \(line (\d+)\)$", text)
    if match:
        line = int(match.group(1))
        text = text[: match.start()]
    return text, line, 0, None


def _native_runtime_error(
    message: str,
    filename: str,
    source: str = "",
    line: int = 0,
    column: int = 0,
    code: str | None = None,
) -> EchoRuntimeError:
    """Map a VM failure onto an Echo diagnostic with file, line and column."""
    if code is None:
        code = "E3902"
    if column <= 0:
        column = _native_column(source, line, code)
    location = SourceLocation(line or 1, column, filename) if line or filename else None
    error_class = _ERROR_CLASSES.get(code, EchoRuntimeError)
    help_text = _HELP_TEXT.get(code or "")
    if help_text is not None:
        return error_class(message, location, help_text=help_text, code=code)
    return error_class(message, location, code=code)


def _native_column(source: str, line: int, code: str) -> int:
    if not source or line < 1:
        return 1
    lines = source.splitlines()
    if line > len(lines):
        return 1
    text = lines[line - 1]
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
