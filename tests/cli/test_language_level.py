from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from echo.cli.main import main
from helpers import ExecutionResult, assert_no_python_leak


def _run_main(argv: list[str]) -> tuple[int, str]:
    stdout = StringIO()
    with redirect_stdout(stdout):
        code = main(argv)
    return code, stdout.getvalue()


def test_level_1_allows_say_and_vars(tmp_path: Path) -> None:
    app = tmp_path / "app.echo"
    app.write_text('n = 3\nsay(n)\n', encoding="utf-8")
    code, output = _run_main(["--level", "1", "--plain", str(app)])
    assert code == 0, output
    assert output.strip() == "3"


def test_level_1_rejects_if(tmp_path: Path) -> None:
    app = tmp_path / "app.echo"
    app.write_text("if true { say(1); }\n", encoding="utf-8")
    code, output = _run_main(["--level", "1", "--plain", str(app)])
    result = ExecutionResult(code, output)
    assert code == 1
    assert_no_python_leak(result)
    assert "level" in output.lower()
    assert "if" in output.lower()


def test_level_2_allows_if(tmp_path: Path) -> None:
    app = tmp_path / "app.echo"
    app.write_text("if true { say(1); }\n", encoding="utf-8")
    code, output = _run_main(["--level", "2", "--plain", str(app)])
    assert code == 0, output
    assert output.strip() == "1"


def test_level_2_rejects_function(tmp_path: Path) -> None:
    app = tmp_path / "app.echo"
    app.write_text("fn f() -> void { say(1); }\nf();\n", encoding="utf-8")
    code, output = _run_main(["--level", "2", "--plain", str(app)])
    assert code == 1
    assert "function" in output.lower() or "level" in output.lower()


def test_level_3_allows_function_and_list(tmp_path: Path) -> None:
    app = tmp_path / "app.echo"
    app.write_text(
        """
fn double(n: int) -> int { return n * 2; }
xs = [1, 2]
say(double(xs[0]))
""",
        encoding="utf-8",
    )
    code, output = _run_main(["--level", "3", "--plain", str(app)])
    assert code == 0, output
    assert output.strip() == "2"


def test_level_3_rejects_import(tmp_path: Path) -> None:
    app = tmp_path / "app.echo"
    app.write_text('import abs from "std/math";\nsay(abs(-1));\n', encoding="utf-8")
    code, output = _run_main(["--level", "3", "--plain", str(app)])
    assert code == 1
    assert "module" in output.lower() or "level" in output.lower()


def test_level_4_rejects_class(tmp_path: Path) -> None:
    app = tmp_path / "app.echo"
    app.write_text("class Point { x: int; }\n", encoding="utf-8")
    code, output = _run_main(["--level", "4", "--plain", str(app)])
    assert code == 1
    assert "class" in output.lower()
