from pathlib import Path

from helpers import assert_no_python_leak, run_echo
from echo.runtime.host import Host

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_playground_worker_host_policy():
    worker = (REPO_ROOT / "docs" / "public" / "echo-playground-worker.js").read_text(encoding="utf-8")
    assert "Host(allow_files=False, allow_run=False, allow_http=False, environ={})" in worker


def test_playground_ui_includes_url_example():
    vue = (REPO_ROOT / "docs" / ".vitepress" / "theme" / "Playground.vue").read_text(encoding="utf-8")
    assert 'id: \'urls\'' in vue or 'id: "urls"' in vue


def test_url_helpers_work_when_http_denied():
    result = run_echo(
        """
say(urlEncode("a b"));
say(httpOk(204));
""",
        host=Host(require_std=False, allow_http=False),
    )
    assert result.exit_code == 0, result.output
    assert result.lines == ["a%20b", "true"]
    assert_no_python_leak(result)


def test_http_get_denied_under_playground_flags():
    result = run_echo(
        'httpGet("https://example.com/");\n',
        host=Host(require_std=False, allow_files=False, allow_run=False, allow_http=False, environ={}),
    )
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "E2801" in result.output
