from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from echo.cli.main import main, run_file
from echo.cli.test_runner import run_tests
from echo.runtime.host import Host


def _run_main(argv: list[str]) -> tuple[int, str]:
    stdout = StringIO()
    with redirect_stdout(stdout):
        code = main(argv)
    return code, stdout.getvalue()


def test_new_creates_scaffold(tmp_path: Path) -> None:
    dest = tmp_path / "demo"
    code, output = _run_main(["new", str(dest)])
    assert code == 0, output
    assert (dest / "main.echo").is_file()
    assert (dest / "main_test.echo").is_file()
    assert (dest / "README.md").is_file()
    assert "Created Echo project" in output


def test_new_refuses_nonempty(tmp_path: Path) -> None:
    dest = tmp_path / "demo"
    dest.mkdir()
    (dest / "existing.txt").write_text("x", encoding="utf-8")
    code, output = _run_main(["new", str(dest)])
    assert code == 1
    assert "not empty" in output


def test_new_scaffold_runs_and_tests(tmp_path: Path) -> None:
    dest = tmp_path / "app"
    code, output = _run_main(["new", str(dest)])
    assert code == 0, output

    stdout = StringIO()
    with redirect_stdout(stdout):
        run_code = run_file(str(dest / "main.echo"), plain=True, host=Host())
    assert run_code == 0
    assert "Hello, Echo!" in stdout.getvalue()

    test_code, _results = run_tests([str(dest)], plain=True)
    assert test_code == 0
