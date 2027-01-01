from __future__ import annotations

from email.message import Message
from http.client import InvalidURL
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from echo.errors import EchoRuntimeError, EchoTypeError, SourceLocation

HttpOpener = Callable[..., object]

DEFAULT_TIMEOUT_SECONDS = 30.0


def _require_utf8_text(value: str, method: str, what: str, location: SourceLocation | None) -> str:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise EchoRuntimeError(
            f"{method}() {what} is not valid Unicode",
            location,
            code="E2852",
        ) from exc
    return value


def _reject_header_injection(value: str, method: str, what: str, location: SourceLocation | None) -> None:
    # CR/LF split the HTTP request (header injection). NUL truncates in C
    # stacks. http.client rejects some CR/LF cases later as ValueError
    # "Invalid header value" (surfaced as "invalid url"); NUL was sent.
    if any(ch in value for ch in "\r\n\x00"):
        raise EchoRuntimeError(
            f"{method}() {what} must not contain CR, LF, or NUL characters",
            location,
            code="E2852",
        )


def _require_url(value: object, method: str, location: SourceLocation | None) -> str:
    if not isinstance(value, str):
        raise EchoTypeError(f"{method}() url must be a string", location, code="E2852")
    if not value:
        raise EchoRuntimeError(f"{method}() url must not be empty", location, code="E2852")
    # CR/LF in the URL split the HTTP request line the same way they split
    # headers. NUL truncates in C stacks. CPython 3.11+ raises InvalidURL
    # (an HTTPException, not ValueError), which used to leak to the user.
    _reject_header_injection(value, method, "url", location)
    if any(ch == " " or ch == "\x7f" or ord(ch) < 32 for ch in value):
        raise EchoRuntimeError(
            f"{method}() url must not contain control characters or spaces",
            location,
            code="E2852",
        )
    # urlopen handles file://, data:, ftp://, and others. file:// would read the
    # local disk even when Host.allow_files is False, and those handlers return
    # responses whose status is None — int(None) leaked TypeError.
    if urlparse(value).scheme.lower() not in {"http", "https"}:
        raise EchoRuntimeError(f"{method}() url must be an http or https URL", location, code="E2852")
    return _require_utf8_text(value, method, "url", location)


def _require_body(value: object, method: str, location: SourceLocation | None) -> str:
    if not isinstance(value, str):
        raise EchoTypeError(f"{method}() body must be a string", location, code="E2852")
    return _require_utf8_text(value, method, "body", location)


def _require_headers(value: object, method: str, location: SourceLocation | None) -> dict[str, str]:
    if not isinstance(value, dict):
        raise EchoTypeError(f"{method}() headers must be a hash", location, code="E2852")
    headers: dict[str, str] = {}
    for key, item in value.items():
        if not isinstance(key, str):
            raise EchoTypeError(f"{method}() header names must be strings", location, code="E2852")
        if not isinstance(item, str):
            raise EchoTypeError(f"{method}() header values must be strings", location, code="E2852")
        name = _require_utf8_text(key, method, "header names", location)
        text = _require_utf8_text(item, method, "header values", location)
        _reject_header_injection(name, method, "header names", location)
        _reject_header_injection(text, method, "header values", location)
        headers[name] = text
    return headers


def _headers_to_hash(headers: Message) -> dict[str, str]:
    result: dict[str, str] = {}
    for key, value in headers.items():
        name = str(key)
        text = str(value)
        if name in result:
            result[name] = f"{result[name]}, {text}"
        else:
            result[name] = text
    return result


def _read_response(response: object) -> dict[str, object]:
    raw_status = getattr(response, "status", None)
    if raw_status is None:
        raw_status = getattr(response, "code", None)
    try:
        status = int(raw_status)
    except (TypeError, ValueError):
        status = 0
    header_map = getattr(response, "headers", None)
    headers = _headers_to_hash(header_map) if isinstance(header_map, Message) else {}
    raw = response.read()  # type: ignore[attr-defined]
    charset = "utf-8"
    if isinstance(header_map, Message):
        charset = header_map.get_content_charset() or "utf-8"
    if isinstance(raw, bytes):
        try:
            body = raw.decode(charset, errors="replace")
        except LookupError:
            # Content-Type may name a charset Python does not know (utf8mb4, binary).
            # Fall back the same way as the utf-8 default: replacement, not a crash.
            body = raw.decode("utf-8", errors="replace")
    else:
        body = str(raw)
    return {
        "status": status,
        "body": body,
        "headers": headers,
    }


def _status_code(value: object, method: str, location: SourceLocation | None) -> int:
    if isinstance(value, bool):
        raise EchoTypeError(f"{method}() status must be an int or response hash", location, code="E2852")
    if isinstance(value, int):
        return value
    if isinstance(value, dict):
        status = value.get("status")
        if isinstance(status, bool) or not isinstance(status, int):
            raise EchoTypeError(f"{method}() response hash needs an int status", location, code="E2852")
        return status
    raise EchoTypeError(f"{method}() status must be an int or response hash", location, code="E2852")


def http_ok(value: object, location: SourceLocation | None = None) -> bool:
    status = _status_code(value, "httpOk", location)
    return 200 <= status <= 299


def http_redirect(value: object, location: SourceLocation | None = None) -> bool:
    status = _status_code(value, "httpRedirect", location)
    return 300 <= status <= 399


def http_request(
    method: str,
    url: object,
    *,
    body: object | None = None,
    headers: object | None = None,
    location: SourceLocation | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    opener: HttpOpener | None = None,
    builtin: str | None = None,
) -> dict[str, object]:
    name = builtin or ("httpGet" if method.upper() == "GET" else "httpPost")
    target = _require_url(url, name, location)
    request_headers = _require_headers(headers, name, location) if headers is not None else {}
    data: bytes | None = None
    if body is not None:
        text = _require_body(body, name, location)
        data = text.encode("utf-8")
        if not any(key.lower() == "content-type" for key in request_headers):
            request_headers = {**request_headers, "Content-Type": "text/plain; charset=utf-8"}
    open_url = opener or urlopen
    try:
        request = Request(target, data=data, headers=request_headers, method=method.upper())
        with open_url(request, timeout=timeout) as response:
            return _read_response(response)
    except HTTPError as exc:
        try:
            return _read_response(exc)
        finally:
            exc.close()
    except URLError as exc:
        reason = exc.reason if exc.reason is not None else exc
        raise EchoRuntimeError(f"http request failed: {reason}", location, code="E2852") from exc
    except TimeoutError as exc:
        raise EchoRuntimeError("http request timed out", location, code="E2852") from exc
    except OSError as exc:
        raise EchoRuntimeError(f"http request failed: {exc}", location, code="E2852") from exc
    except (ValueError, InvalidURL) as exc:
        # InvalidURL is HTTPException, not ValueError (3.12+). Space/tab in
        # the URL path still have to become E2852 rather than a Python leak.
        raise EchoRuntimeError(f"invalid url: {exc}", location, code="E2852") from exc


def http_get(
    url: object,
    headers: object | None = None,
    *,
    location: SourceLocation | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    opener: HttpOpener | None = None,
    builtin: str = "httpGet",
) -> dict[str, object]:
    return http_request(
        "GET",
        url,
        headers=headers,
        location=location,
        timeout=timeout,
        opener=opener,
        builtin=builtin,
    )


def http_post(
    url: object,
    body: object,
    headers: object | None = None,
    *,
    location: SourceLocation | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    opener: HttpOpener | None = None,
    builtin: str = "httpPost",
) -> dict[str, object]:
    return http_request(
        "POST",
        url,
        body=body,
        headers=headers,
        location=location,
        timeout=timeout,
        opener=opener,
        builtin=builtin,
    )
