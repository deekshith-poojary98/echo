from echo.cli.main import main
from echo.ide.runner import run_source


def test_ide_help_exits_zero():
    try:
        main(["ide", "-h"])
    except SystemExit as exc:
        assert exc.code == 0
    else:
        raise AssertionError("expected SystemExit from -h")


def test_run_source_captures_say():
    result = run_source('say("hi");')
    assert result.exit_code == 0
    assert "hi" in result.output


def test_run_source_captures_error():
    result = run_source("say(noSuchName);")
    assert result.exit_code == 1
    assert result.stdout == ""
    assert result.stderr.strip() != ""


def test_run_source_unbounded_recursion_is_echo_error():
    result = run_source(
        """
fn f() {
    f();
}
f();
"""
    )
    assert result.exit_code == 1
    assert "nested too deeply" in result.stderr
    assert "E2797" in result.stderr
    assert "RecursionError" not in result.output


def test_run_source_ask_reads_from_supplied_stdin():
    import io

    result = run_source(
        'name: str = ask("Name: ");\nsay("Hi ${name}");\n',
        stdin=io.StringIO("Ada\n"),
    )
    assert result.exit_code == 0
    assert result.stdout == "Name: Hi Ada\n"


def test_run_source_ask_without_stdin_reports_end_of_input_instead_of_hanging():
    result = run_source('x: str = ask("> ");\nsay(x);\n')
    assert result.exit_code == 1
    assert "E2824" in result.stderr


def test_run_source_streams_output_as_it_is_produced():
    chunks: list[str] = []
    result = run_source('say("one");\nsay("two");\n', on_stdout=chunks.append)
    assert result.exit_code == 0
    assert "".join(chunks) == result.stdout == "one\ntwo\n"
    assert len(chunks) >= 2


def test_bank_account_example_runs_with_scripted_input():
    import io
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "examples" / "bank_account.echo"
    result = run_source(
        path.read_text(encoding="utf-8"),
        path=path,
        stdin=io.StringIO("deposit\n50\nbalance\nexit\n"),
    )
    assert result.exit_code == 0, result.stderr
    assert "Deposited $50.0." in result.stdout
    assert "Goodbye." in result.stdout


def test_ide_child_process_reads_piped_input_and_reports_exit_code(tmp_path):
    import subprocess
    import sys

    source = tmp_path / "prog.echo"
    source.write_text('name: str = ask("Name: ");\nsay("Hi ${name}");\nexit(3);\n', encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, "-m", "echo.ide.child", str(source), "<ide>"],
        input="Ada\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert completed.stdout == "Name: Hi Ada\n"
    assert completed.returncode == 3


def test_ide_child_process_reports_diagnostics_on_stderr(tmp_path):
    import subprocess
    import sys

    source = tmp_path / "bad.echo"
    source.write_text("say(missing);\n", encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, "-m", "echo.ide.child", str(source), "<ide>"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert completed.returncode == 1
    assert "--> <ide>:1:5" in completed.stderr


def test_explorer_lists_folders_first_and_hides_dotfiles(tmp_path):
    from echo.ide.files import list_directory

    (tmp_path / "zeta").mkdir()
    (tmp_path / "alpha").mkdir()
    (tmp_path / ".git").mkdir()
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "b.echo").write_text("")
    (tmp_path / "A.echo").write_text("")
    (tmp_path / ".env").write_text("")
    names = [entry.name for entry in list_directory(tmp_path)]
    assert names == ["alpha", "zeta", "A.echo", "b.echo"]


def test_explorer_lists_missing_directory_as_empty(tmp_path):
    from echo.ide.files import list_directory

    assert list_directory(tmp_path / "nope") == []


def test_new_file_path_validates_and_defaults_extension(tmp_path):
    import pytest

    from echo.ide.files import new_file_path

    assert new_file_path(tmp_path, " app ") == tmp_path / "app.echo"
    assert new_file_path(tmp_path, "notes.txt") == tmp_path / "notes.txt"
    for bad in ("", "  ", "..", "a/b", "a\\b"):
        with pytest.raises(ValueError):
            new_file_path(tmp_path, bad)
    (tmp_path / "taken.echo").write_text("")
    with pytest.raises(ValueError, match="already exists"):
        new_file_path(tmp_path, "taken")


def test_is_inside_follows_real_paths(tmp_path):
    from echo.ide.files import is_inside

    (tmp_path / "sub").mkdir()
    assert is_inside(tmp_path / "sub" / "x.echo", tmp_path)
    assert not is_inside(tmp_path.parent / "other.echo", tmp_path)


def test_read_openable_text_rejects_fifo_without_hanging(tmp_path):
    import os
    from concurrent.futures import ThreadPoolExecutor

    import pytest

    from echo.ide.files import read_openable_text, write_openable_text

    if not hasattr(os, "mkfifo"):
        pytest.skip("FIFOs are not available on this platform")
    os.mkfifo(tmp_path / "pipe")

    def open_fifo():
        return read_openable_text(tmp_path / "pipe")

    def save_fifo():
        write_openable_text(tmp_path / "pipe", "hello")

    with ThreadPoolExecutor(max_workers=1) as pool:
        with pytest.raises(OSError, match="regular file"):
            pool.submit(open_fifo).result(timeout=2)
        with pytest.raises(OSError, match="regular file"):
            pool.submit(save_fifo).result(timeout=2)


def test_read_openable_text_rejects_directory(tmp_path):
    import pytest

    from echo.ide.files import read_openable_text, write_openable_text

    folder = tmp_path / "dir"
    folder.mkdir()
    with pytest.raises(OSError, match="regular file"):
        read_openable_text(folder)
    with pytest.raises(OSError, match="regular file"):
        write_openable_text(folder, "nope")


def test_read_openable_text_reads_regular_file(tmp_path):
    from echo.ide.files import read_openable_text, write_openable_text

    path = tmp_path / "app.echo"
    write_openable_text(path, 'say("hi");\n')
    assert read_openable_text(path) == 'say("hi");\n'


def test_read_openable_text_rejects_dev_zero_without_hanging():
    import os
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path

    import pytest

    from echo.ide.files import read_openable_text

    if not os.path.exists("/dev/zero"):
        pytest.skip("/dev/zero is not available")
    with ThreadPoolExecutor(max_workers=1) as pool:
        with pytest.raises(OSError, match="regular file"):
            pool.submit(read_openable_text, Path("/dev/zero")).result(timeout=2)


def test_kill_process_tree_reaps_grandchildren():
    import os
    import subprocess
    import sys
    import time
    from pathlib import Path

    import pytest

    from echo.ide.process import kill_process_tree, popen_kwargs

    if not Path("/proc").is_dir():
        pytest.skip("Linux /proc required to observe grandchild PIDs")

    proc = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import subprocess, sys; subprocess.run(['sleep', '30']); sys.exit(0)",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **popen_kwargs(),
    )
    children: list[int] = []
    deadline = time.time() + 2
    while time.time() < deadline and not children:
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                ppid = int(Path(f"/proc/{pid}/stat").read_text().split()[3])
            except (OSError, IndexError, ValueError):
                continue
            if ppid == proc.pid:
                children.append(int(pid))
        if not children:
            time.sleep(0.05)
    assert children, "expected the child to spawn sleep"
    kill_process_tree(proc)
    time.sleep(0.3)
    assert proc.poll() is not None
    still = [pid for pid in children if Path(f"/proc/{pid}").exists()]
    assert still == []
