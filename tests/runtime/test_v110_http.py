from __future__ import annotations

from email.message import EmailMessage
from io import BytesIO

from echo.core.httputil import http_get, http_post
from echo.errors import EchoRuntimeError, EchoTypeError
from echo.runtime.host import Host
from helpers import assert_no_python_leak, run_echo


class _FakeResponse:
    def __init__(self, status: int, body: bytes, headers: dict[str, str] | None = None):
        self.status = status
        self.code = status
        self.headers = EmailMessage()
        for key, value in (headers or {"Content-Type": "text/plain; charset=utf-8"}).items():
            self.headers[key] = value
        self._body = BytesIO(body)

    def read(self) -> bytes:
        return self._body.read()

    def __enter__(self):
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_http_get_returns_status_body_headers(monkeypatch):
    def fake_open(request, timeout=30.0):
        assert request.get_method() == "GET"
        assert request.full_url == "https://example.com/ping"
        return _FakeResponse(200, b"pong", {"Content-Type": "text/plain", "X-Test": "1"})

    monkeypatch.setattr("echo.core.httputil.urlopen", fake_open)
    result = run_echo(
        """
resp: hash = httpGet("https://example.com/ping");
say(resp["status"]);
say(resp["body"]);
say(resp["headers"]["X-Test"]);
"""
    )
    assert result.exit_code == 0, result.output
    assert result.lines == ["200", "pong", "1"]


def test_http_post_sends_body(monkeypatch):
    seen: dict[str, object] = {}

    def fake_open(request, timeout=30.0):
        seen["method"] = request.get_method()
        seen["url"] = request.full_url
        seen["body"] = request.data
        seen["content_type"] = request.get_header("Content-type")
        return _FakeResponse(201, b"created")

    monkeypatch.setattr("echo.core.httputil.urlopen", fake_open)
    result = run_echo(
        """
resp: hash = httpPost("https://example.com/items", "hello");
say(resp["status"]);
say(resp["body"]);
"""
    )
    assert result.exit_code == 0, result.output
    assert result.lines == ["201", "created"]
    assert seen["method"] == "POST"
    assert seen["url"] == "https://example.com/items"
    assert seen["body"] == b"hello"
    assert "text/plain" in str(seen["content_type"])


def test_http_get_method_form(monkeypatch):
    monkeypatch.setattr(
        "echo.core.httputil.urlopen",
        lambda request, timeout=30.0: _FakeResponse(200, b"ok"),
    )
    result = run_echo('resp: hash = "https://example.com/".httpGet();\nsay(resp["body"]);\n')
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "ok"


def test_http_non_2xx_still_returns_hash(monkeypatch):
    from urllib.error import HTTPError

    def fake_open(request, timeout=30.0):
        raise HTTPError(
            request.full_url,
            404,
            "Not Found",
            EmailMessage(),
            BytesIO(b"missing"),
        )

    monkeypatch.setattr("echo.core.httputil.urlopen", fake_open)
    result = run_echo(
        """
resp: hash = httpGet("https://example.com/missing");
say(resp["status"]);
say(resp["body"]);
"""
    )
    assert result.exit_code == 0, result.output
    assert result.lines == ["404", "missing"]


def test_http_denied_on_restricted_host():
    result = run_echo('httpGet("https://example.com/");\n', host=Host(require_std=False, allow_http=False))
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "E2801" in result.output


def test_http_post_denied_on_restricted_host():
    result = run_echo('httpPost("https://example.com/", "x");\n', host=Host(require_std=False, allow_http=False))
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "E2801" in result.output


def test_http_get_bad_url_type():
    result = run_echo("httpGet(1);\n")
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "E2852" in result.output


def test_http_unknown_charset_does_not_leak_lookup_error(monkeypatch):
    monkeypatch.setattr(
        "echo.core.httputil.urlopen",
        lambda request, timeout=30.0: _FakeResponse(
            200,
            b"pong",
            {"Content-Type": "text/plain; charset=utf8mb4"},
        ),
    )
    result = run_echo(
        """
resp: hash = httpGet("https://example.com/ping");
say(resp["status"]);
say(resp["body"]);
"""
    )
    assert result.exit_code == 0, result.output
    assert_no_python_leak(result)
    assert result.lines == ["200", "pong"]


def test_read_response_unknown_charset_falls_back_to_utf8():
    from echo.core.httputil import _read_response

    response = _FakeResponse(
        200,
        b"hello",
        {"Content-Type": "text/plain; charset=not-a-real-encoding"},
    )
    try:
        payload = _read_response(response)
    except LookupError as exc:
        raise AssertionError("LookupError leaked from _read_response") from exc
    assert payload["status"] == 200
    assert payload["body"] == "hello"


def test_http_network_failure_is_e2852(monkeypatch):
    from urllib.error import URLError

    def fake_open(request, timeout=30.0):
        raise URLError("connection refused")

    monkeypatch.setattr("echo.core.httputil.urlopen", fake_open)
    result = run_echo('httpGet("https://example.com/");\n')
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "E2852" in result.output


def test_httputil_direct_rejects_non_string_body():
    try:
        http_post("https://example.com/", 1)
        raise AssertionError("expected EchoTypeError")
    except EchoTypeError as exc:
        assert exc.code == "E2852"


def test_httputil_empty_url_aborts():
    try:
        http_get("")
        raise AssertionError("expected EchoRuntimeError")
    except EchoRuntimeError as exc:
        assert exc.code == "E2852"


def test_http_url_with_nul_is_echo_error_not_python():
    result = run_echo(
        """
url: str = parseJson("\\"http://example.com/\\\\u0000\\"");
say(httpGet(url));
"""
    )
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "E2852" in result.output
    assert "NUL" in result.output


def test_httputil_rejects_nul_url():
    try:
        http_get("http://example.com/\x00")
        raise AssertionError("expected EchoRuntimeError")
    except EchoRuntimeError as exc:
        assert exc.code == "E2852"
        assert "NUL" in exc.message


def test_http_file_url_is_echo_error_not_python():
    result = run_echo('say(httpGet("file:///tmp/echo_secret_test.txt"));\n')
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "E2852" in result.output
    assert "http or https" in result.output


def test_http_data_url_is_echo_error_not_python():
    result = run_echo('say(httpGet("data:text/plain,hello"));\n')
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "E2852" in result.output
    assert "http or https" in result.output


def test_http_ftp_url_is_echo_error_not_python():
    result = run_echo('say(httpGet("ftp://127.0.0.1:1/"));\n')
    assert result.exit_code == 1
    assert_no_python_leak(result)
    assert "E2852" in result.output
    assert "http or https" in result.output


def test_http_get_or_file_url_returns_fallback():
    result = run_echo('say(httpGetOr("file:///tmp/echo_secret_test.txt", "offline"));\n')
    assert result.exit_code == 0, result.output
    assert_no_python_leak(result)
    assert result.output.strip() == "offline"


def test_httputil_rejects_file_url():
    try:
        http_get("file:///tmp/echo_secret_test.txt")
        raise AssertionError("expected EchoRuntimeError")
    except EchoRuntimeError as exc:
        assert exc.code == "E2852"
        assert "http or https" in exc.message


def test_read_response_missing_status_does_not_leak_type_error():
    from echo.core.httputil import _read_response

    class _NoStatus:
        status = None
        code = None
        headers = EmailMessage()

        def read(self) -> bytes:
            return b"body"

    try:
        payload = _read_response(_NoStatus())
    except TypeError as exc:
        raise AssertionError("TypeError leaked from _read_response") from exc
    assert payload["status"] == 0
    assert payload["body"] == "body"


def test_playground_worker_denies_http():
    worker = ( __import__("pathlib").Path(__file__).resolve().parents[2]
        / "docs"
        / "public"
        / "echo-playground-worker.js"
    ).read_text(encoding="utf-8")
    assert "allow_http=False" in worker
