from helpers import assert_no_python_leak, run_echo
from echo.runtime.host import Host


def test_mkdir_all_creates_parents(tmp_path):
    result = run_echo(
        """
mkdirAll("a/b/c");
say(isDir("a/b/c"));
""",
        host=Host(require_std=False, cwd=tmp_path),
    )
    assert result.exit_code == 0
    assert result.output.strip() == "true"
    assert (tmp_path / "a" / "b" / "c").is_dir()


def test_mkdir_all_existing_directory_is_ok(tmp_path):
    (tmp_path / "out").mkdir()
    result = run_echo('mkdirAll("out");\nsay(isDir("out"));\n', host=Host(require_std=False, cwd=tmp_path))
    assert result.exit_code == 0
    assert result.output.strip() == "true"


def test_mkdir_all_file_in_the_way_aborts(tmp_path):
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
    result = run_echo('mkdirAll("notes.txt");\n', host=Host(require_std=False, cwd=tmp_path))
    assert result.exit_code == 1
    assert "file in the way" in result.output


def test_mkdir_all_method_form(tmp_path):
    result = run_echo('"deep/nested".mkdirAll();\nsay(isDir("deep/nested"));\n', host=Host(require_std=False, cwd=tmp_path))
    assert result.exit_code == 0
    assert result.output.strip() == "true"


def test_mkdir_all_denied_on_restricted_host():
    result = run_echo('mkdirAll("out");\n', host=Host(require_std=False, allow_files=False))
    assert result.exit_code == 1
    assert "not available" in result.output


def test_remove_tree_deletes_directory_tree(tmp_path):
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    (nested / "f.txt").write_text("hi", encoding="utf-8")
    result = run_echo(
        """
removeTree("a");
say(isDir("a"));
""",
        host=Host(require_std=False, cwd=tmp_path),
    )
    assert result.exit_code == 0
    assert result.output.strip() == "false"
    assert not (tmp_path / "a").exists()


def test_remove_tree_deletes_file(tmp_path):
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
    result = run_echo(
        """
removeTree("notes.txt");
say(fileExists("notes.txt"));
""",
        host=Host(require_std=False, cwd=tmp_path),
    )
    assert result.exit_code == 0
    assert result.output.strip() == "false"


def test_remove_tree_missing_aborts(tmp_path):
    result = run_echo('removeTree("missing");\n', host=Host(require_std=False, cwd=tmp_path))
    assert result.exit_code == 1
    assert "not found" in result.output


def test_remove_tree_denied_on_restricted_host(tmp_path):
    (tmp_path / "out").mkdir()
    result = run_echo('removeTree("out");\n', host=Host(require_std=False, allow_files=False, cwd=tmp_path))
    assert result.exit_code == 1
    assert "not available" in result.output


def test_remove_tree_unlinks_symlink_not_target_tree(tmp_path):
    target = tmp_path / "keepdir"
    target.mkdir()
    (target / "secret.txt").write_text("secret", encoding="utf-8")
    link = tmp_path / "aliasdir"
    link.symlink_to("keepdir")
    result = run_echo(
        """
removeTree("aliasdir");
say(isDir("keepdir"));
""",
        host=Host(require_std=False, cwd=tmp_path),
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "true"
    assert target.is_dir()
    assert (target / "secret.txt").read_text(encoding="utf-8") == "secret"
    assert not link.exists()
    assert not link.is_symlink()


def test_remove_tree_unlinks_symlink_to_file(tmp_path):
    real = tmp_path / "notes.txt"
    real.write_text("keep me", encoding="utf-8")
    link = tmp_path / "alias.txt"
    link.symlink_to("notes.txt")
    result = run_echo(
        """
removeTree("alias.txt");
say(fileExists("notes.txt"));
""",
        host=Host(require_std=False, cwd=tmp_path),
    )
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "true"
    assert real.is_file()
    assert real.read_text(encoding="utf-8") == "keep me"
    assert not link.is_symlink()


def test_remove_tree_root_is_echo_error_not_wipe(monkeypatch):
    # Unix `rm -rf /` refuses without --no-preserve-root. removeTree("/") used
    # to call shutil.rmtree("/") and walk the whole filesystem. Never let the
    # real rmtree run against "/" even if the guard regresses.
    def fake_rmtree(path, *args, **kwargs):
        raise AssertionError(f"shutil.rmtree must not be called on {path}")

    monkeypatch.setattr("echo.runtime.host.shutil.rmtree", fake_rmtree)
    for source in (
        'removeTree("/");\nsay("reached");\n',
        'removeTree("/.");\nsay("reached");\n',
        'removeTree("/..");\nsay("reached");\n',
        'removeTree("//");\nsay("reached");\n',
        '"/".removeTree();\nsay("reached");\n',
    ):
        result = run_echo(source)
        assert result.exit_code == 1, source
        assert_no_python_leak(result)
        assert "filesystem root" in result.output
        assert "E2802" in result.output
        assert "reached" not in result.lines


def test_remove_tree_dotdot_from_filesystem_root_is_echo_error_not_wipe(monkeypatch):
    from pathlib import Path

    def fake_rmtree(path, *args, **kwargs):
        raise AssertionError(f"shutil.rmtree must not be called on {path}")

    monkeypatch.setattr("echo.runtime.host.shutil.rmtree", fake_rmtree)
    result = run_echo('removeTree("..");\nsay("reached");\n', host=Host(require_std=False, cwd=Path("/")))
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "filesystem root" in result.output
    assert "E2802" in result.output
    assert "reached" not in result.lines


def test_remove_tree_symlink_to_root_unlinks_link_not_root(tmp_path, monkeypatch):
    # A symlink named "root" pointing at / is a directory *entry*. removeTree
    # must unlink it (like rm) instead of following and wiping the filesystem.
    from pathlib import Path

    link = tmp_path / "root"
    link.symlink_to("/")

    def fake_rmtree(path, *args, **kwargs):
        raise AssertionError(f"shutil.rmtree must not be called on {path}")

    monkeypatch.setattr("echo.runtime.host.shutil.rmtree", fake_rmtree)
    result = run_echo('removeTree("root");\nsay("ok");\n', host=Host(require_std=False, cwd=tmp_path))
    assert result.exit_code == 0, result.output
    assert_no_python_leak(result)
    assert result.output.strip() == "ok"
    assert not link.exists()
    assert Path("/").is_dir()


def test_remove_tree_empty_path_does_not_delete_cwd(tmp_path):
    # Path("") joins as cwd, so removeTree("") used to rmtree the working
    # directory and return success — e.g. removeTree(envOr("OUT_DIR", "")).
    keep = tmp_path / "keep.txt"
    keep.write_text("precious", encoding="utf-8")
    nested = tmp_path / "sub"
    nested.mkdir()
    (nested / "x.txt").write_text("x", encoding="utf-8")
    result = run_echo('removeTree("");\nsay("reached");\n', host=Host(require_std=False, cwd=tmp_path))
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "must not be empty" in result.output
    assert "E2802" in result.output
    assert "reached" not in result.lines
    assert keep.read_text(encoding="utf-8") == "precious"
    assert (nested / "x.txt").read_text(encoding="utf-8") == "x"

    result = run_echo('"".removeTree();\nsay("reached");\n', host=Host(require_std=False, cwd=tmp_path))
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "must not be empty" in result.output
    assert keep.read_text(encoding="utf-8") == "precious"


def test_remove_tree_dotdot_deletes_parent_without_false_error(tmp_path):
    # resolve_path(follow_symlinks=False) used to keep a trailing ".." segment.
    # shutil.rmtree then emptied the parent and raised ENOENT, so Echo reported
    # "path not found" after destroying sibling files.
    victim = tmp_path / "victim"
    work = victim / "work"
    work.mkdir(parents=True)
    (work / "keep.txt").write_text("keep", encoding="utf-8")
    sibling = victim / "sibling.txt"
    sibling.write_text("sibling", encoding="utf-8")
    result = run_echo('removeTree("..");\nsay("done");\n', host=Host(require_std=False, cwd=work))
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "done"
    assert not victim.exists()
    assert tmp_path.is_dir()


def test_remove_tree_path_with_trailing_dotdot_is_normalized(tmp_path):
    victim = tmp_path / "victim"
    scratch = victim / "scratch"
    scratch.mkdir(parents=True)
    (victim / "keep.txt").write_text("keep", encoding="utf-8")
    result = run_echo('removeTree("scratch/..");\nsay("done");\n', host=Host(require_std=False, cwd=victim))
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "done"
    assert not victim.exists()
    assert tmp_path.is_dir()


def test_resolve_path_without_follow_normalizes_dotdot(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    host = Host(require_std=False, cwd=work)
    assert host.resolve_path("..", follow_symlinks=False) == tmp_path.resolve()
    assert host.resolve_path(".", follow_symlinks=False) == work.resolve()
    alias = work / "alias"
    alias.symlink_to("missing-target")
    unresolved = host.resolve_path("alias", follow_symlinks=False)
    assert unresolved.parent == work.resolve()
    assert unresolved.name == "alias"
    assert unresolved.is_symlink()
