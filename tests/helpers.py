from __future__ import annotations

from dataclasses import dataclass
from io import StringIO
from contextlib import redirect_stdout
from pathlib import Path

from echo.cli.main import run_file, run_source
from echo.runtime.host import Host


REPO_ROOT = Path(__file__).resolve().parents[1]

PYTHON_EXCEPTION_NAMES = (
    "ValueError",
    "TypeError",
    "IndexError",
    "KeyError",
    "AttributeError",
    "NameError",
    "ZeroDivisionError",
    "RuntimeError",
    "StopIteration",
    "RecursionError",
    "OverflowError",
    "MemoryError",
)


@dataclass
class ExecutionResult:
    exit_code: int
    output: str

    @property
    def lines(self) -> list[str]:
        return self.output.splitlines()


def full_prelude_host(**kwargs) -> Host:
    """Host with the legacy dual-path prelude (peeled std names included)."""
    kwargs.setdefault("require_std", False)
    return Host(**kwargs)


def run_echo(
    source: str,
    *,
    filename: str = "<test>",
    host: Host | None = None,
    stdin_lines: list[str] | None = None,
    runtime: str = "python",
) -> ExecutionResult:
    host = host if host is not None else full_prelude_host()
    if runtime == "native":
        # Rust println bypasses Python redirect_stdout; use the VM's captured buffer.
        from echo.errors import EchoError
        from echo.runtime.native import run_native_source

        try:
            exit_code, output = run_native_source(source, filename, host=host, capture=True)
        except EchoError as exc:
            return ExecutionResult(1, f"Error: {exc}\n")
        except Exception as exc:  # noqa: BLE001 — unexpected leak
            raise AssertionError(
                f"native run failed: {type(exc).__name__}: {exc}"
            ) from exc
        return ExecutionResult(exit_code, output)

    stdout = StringIO()
    with redirect_stdout(stdout):
        try:
            if stdin_lines is None:
                exit_code = run_source(
                    source, filename=filename, plain=True, host=host, runtime=runtime
                )
            else:
                from unittest.mock import patch

                answers = iter(stdin_lines)

                def _fake_input(_prompt: object = "") -> str:
                    try:
                        return next(answers)
                    except StopIteration as exc:
                        raise EOFError from exc

                with patch("builtins.input", side_effect=_fake_input):
                    exit_code = run_source(
                        source, filename=filename, plain=True, host=host, runtime=runtime
                    )
        except Exception as exc:  # noqa: BLE001 — leak detector
            raise AssertionError(
                f"Python exception leaked to the Echo user: {type(exc).__name__}: {exc}"
            ) from exc
    return ExecutionResult(exit_code, stdout.getvalue())


def assert_runtime_parity(
    source: str,
    *,
    filename: str = "<parity>",
    host: Host | None = None,
) -> None:
    """Run the same program on python and native; require matching exit + stdout."""
    host = host if host is not None else Host(require_std=True)
    py = run_echo(source, filename=filename, host=host, runtime="python")
    nat = run_echo(source, filename=filename, host=host, runtime="native")
    assert nat.exit_code == py.exit_code, (
        f"exit mismatch python={py.exit_code} native={nat.exit_code}\n"
        f"python out:\n{py.output!r}\nnative out:\n{nat.output!r}"
    )
    assert nat.output.strip() == py.output.strip(), (
        f"output mismatch\npython:\n{py.output!r}\nnative:\n{nat.output!r}"
    )


def assert_no_python_leak(result: ExecutionResult) -> None:
    for name in PYTHON_EXCEPTION_NAMES:
        assert f"{name}:" not in result.output, result.output
        assert f"{name}(" not in result.output, result.output
    lower = result.output.lower()
    assert "invalid literal" not in lower, result.output
    assert "not supported between instances" not in lower, result.output
    assert "object is not iterable" not in lower, result.output
    assert "traceback (most recent call last)" not in lower, result.output


def run_echo_file(path: Path, *, stdin_lines: list[str] | None = None) -> ExecutionResult:
    """Run a real .echo path via ModuleLoader (imports / std/… work)."""
    stdout = StringIO()
    with redirect_stdout(stdout):
        try:
            if stdin_lines is None:
                exit_code = run_file(str(path), plain=True)
            else:
                from unittest.mock import patch

                answers = iter(stdin_lines)

                def _fake_input(_prompt: object = "") -> str:
                    try:
                        return next(answers)
                    except StopIteration as exc:
                        raise EOFError from exc

                with patch("builtins.input", side_effect=_fake_input):
                    exit_code = run_file(str(path), plain=True)
        except Exception as exc:  # noqa: BLE001 — leak detector
            raise AssertionError(
                f"Python exception leaked to the Echo user: {type(exc).__name__}: {exc}"
            ) from exc
    return ExecutionResult(exit_code, stdout.getvalue())
