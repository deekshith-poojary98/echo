from __future__ import annotations

import base64
import binascii

from echo.errors import EchoRuntimeError, EchoTypeError, SourceLocation


def _require_string(
    value: object,
    method: str,
    what: str,
    location: SourceLocation | None,
) -> str:
    if not isinstance(value, str):
        raise EchoTypeError(f"{method}() {what} must be a string", location, code="E2854")
    return value


def base64_encode(text: object, location: SourceLocation | None = None) -> str:
    raw = _require_string(text, "base64Encode", "text", location)
    try:
        return base64.b64encode(raw.encode("utf-8")).decode("ascii")
    except UnicodeEncodeError as exc:
        # Unpaired surrogates cannot be UTF-8 encoded. CLI / run_source only
        # catch EchoError, so this must not leak UnicodeEncodeError.
        raise EchoRuntimeError(
            "base64Encode() text is not valid Unicode",
            location,
            code="E2854",
        ) from exc


def base64_decode(text: object, location: SourceLocation | None = None) -> str:
    encoded = _require_string(text, "base64Decode", "text", location)
    try:
        raw = base64.b64decode(encoded, validate=True)
    except binascii.Error as exc:
        reason = "has incorrect padding" if "padding" in str(exc).lower() else "is not valid base64"
        raise EchoRuntimeError(
            f"base64Decode() input {reason}",
            location,
            help_text="Use only the characters A-Z a-z 0-9 + / and trailing = padding.",
            code="E2854",
        ) from exc
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise EchoRuntimeError(
            f"base64Decode() result is not valid UTF-8 text (byte 0x{raw[exc.start]:02X} at offset {exc.start})",
            location,
            help_text="base64Decode() returns a str, so the decoded bytes must be UTF-8.",
            code="E2854",
        ) from exc
