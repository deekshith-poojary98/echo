from pathlib import Path

from helpers import assert_no_python_leak, run_echo
from echo.runtime.host import Host
from echo.runtime import interpreter as interpreter_mod

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_playground_worker_host_policy():
    worker = (REPO_ROOT / "docs" / "public" / "echo-playground-worker.js").read_text(encoding="utf-8")
    assert "Host(allow_files=False, allow_run=False, allow_http=False, environ={})" in worker


def test_playground_ui_includes_url_example():
    script = (REPO_ROOT / "docs" / "classic" / "playground.js").read_text(encoding="utf-8")
    assert 'id: "urls"' in script or "id: 'urls'" in script


def test_playground_asks_with_inline_input():
    script = (REPO_ROOT / "docs" / "classic" / "playground.js").read_text(encoding="utf-8")
    page = (REPO_ROOT / "docs" / "classic" / "playground.html").read_text(encoding="utf-8")
    assert "window.prompt" not in script
    assert 'id="stdin"' in page
    assert 'id="stdin-row"' in page
    assert "Waiting for input" in script


def test_playground_worker_cancels_ask_before_next_run():
    """Run while ask() is waiting must abort the blocked input, then serialize Python.

    The inline stdin row is not modal (unlike window.prompt). Clicking Run hid
    it and posted another run while Pyodide was still inside run_sync(ask),
    so two runPythonAsync calls overlapped or the worker stayed blocked with
    no input field.
    """
    worker = (REPO_ROOT / "docs" / "public" / "echo-playground-worker.js").read_text(encoding="utf-8")
    assert "let runChain" in worker
    assert "async function handleControlMessage" in worker
    onmessage = worker.split("self.onmessage", 1)[1]
    assert "runPythonAsync" not in onmessage
    run_sync_path = onmessage.split("data.type === 'run'")[1].split("runChain")[0]
    assert "rejectPendingAsk" in run_sync_path
    assert "runPythonAsync" in worker.split("async function handleControlMessage", 1)[1]


def test_playground_run_while_waiting_starts_a_new_run():
    script = (REPO_ROOT / "docs" / "classic" / "playground.js").read_text(encoding="utf-8")
    run_click = script.split('getElementById("run")')[1]
    assert "runId += 1" in run_click
    assert 'type: "run"' in run_click
    assert "hideStdin" in run_click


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


def test_interpreter_runs_when_threads_cannot_start(monkeypatch):
    def boom(self):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(interpreter_mod.threading.Thread, "start", boom)
    result = run_echo('say("Hello, Echo!");\n')
    assert result.exit_code == 0, result.output
    assert result.lines == ["Hello, Echo!"]
    assert_no_python_leak(result)
