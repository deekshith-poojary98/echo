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
) -> ExecutionResult:
    host = host if host is not None else full_prelude_host()
    stdout = StringIO()
    with redirect_stdout(stdout):
        try:
            if stdin_lines is None:
                exit_code = run_source(source, filename=filename, plain=True, host=host)
            else:
                from unittest.mock import patch

                answers = iter(stdin_lines)

                def _fake_input(_prompt: object = "") -> str:
                    try:
                        return next(answers)
                    except StopIteration as exc:
                        raise EOFError from exc

                with patch("builtins.input", side_effect=_fake_input):
                    exit_code = run_source(source, filename=filename, plain=True, host=host)
        except Exception as exc:  # noqa: BLE001 — leak detector
            raise AssertionError(
                f"Python exception leaked to the Echo user: {type(exc).__name__}: {exc}"
            ) from exc
    return ExecutionResult(exit_code, stdout.getvalue())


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
