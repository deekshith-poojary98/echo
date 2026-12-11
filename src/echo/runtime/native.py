"""Bridge to the Rust echo_vm extension (optional)."""

from __future__ import annotations

from echo.errors import EchoError, EchoRuntimeError
from echo.frontend.ast.nodes import Program
from echo.frontend.lexer import Lexer
from echo.frontend.parser import Parser
from echo.runtime.compiler import NativeCompileError, compile_program
from echo.runtime.host import Host
from echo.semantics.analyzer import SemanticAnalyzer


class NativeRuntimeUnavailable(EchoError):
    def __init__(self, detail: str) -> None:
        super().__init__(
            f"native runtime unavailable: {detail}",
            help_text="Build crates/echo-vm (maturin develop) or use --runtime python.",
            code="E3900",
        )


def _load_echo_vm():
    try:
        import echo_vm  # type: ignore
    except ImportError as exc:
        raise NativeRuntimeUnavailable(str(exc)) from exc
    return echo_vm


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
    chunk = compile_source(source, filename, host=host)
    echo_vm = _load_echo_vm()
    try:
        # quiet=True for tests/harness (capture buffer only); CLI prints live.
        code, output = echo_vm.execute(chunk, quiet=capture)
    except RuntimeError as exc:
        raise EchoRuntimeError(str(exc), code="E3902") from exc
    if not capture and output:
        # Non-capture path already printed inside the VM.
        pass
    return int(code), str(output)


def run_native_program(program: Program) -> tuple[int, str]:
    chunk = compile_program(program)
    echo_vm = _load_echo_vm()
    try:
        code, output = echo_vm.execute(chunk)
    except RuntimeError as exc:
        raise EchoRuntimeError(str(exc), code="E3902") from exc
    return int(code), str(output)


__all__ = [
    "NativeCompileError",
    "NativeRuntimeUnavailable",
    "compile_source",
    "run_native_program",
    "run_native_source",
]
