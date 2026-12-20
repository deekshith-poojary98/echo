from __future__ import annotations

import json
import math

from echo.errors import EchoRuntimeError, EchoTypeError, SourceLocation


def as_unicode_text(raw: str, location: SourceLocation | None = None) -> str:
    """Return a UTF-8-encodable string, combining UTF-16 surrogate pairs.

    ``json.loads`` already turns ``\\uD800\\uDC00`` into U+10000, but PyYAML
    leaves the two surrogates in the Python string. Unpaired surrogates are
    not Unicode scalar values: ``urlEncode`` / ``base64Encode`` / ``httpPost``
    then leak ``UnicodeEncodeError`` because CLI / run_source only catch
    ``EchoError``.
    """
    try:
        text = raw.encode("utf-16", "surrogatepass").decode("utf-16")
        text.encode("utf-8")
        return text
    except UnicodeError as exc:
        raise EchoRuntimeError(
            "JSON string is not valid Unicode",
            location,
            code="E2806",
        ) from exc


def parse_json(text: object, location: SourceLocation | None = None) -> object:
    if not isinstance(text, str):
        raise EchoTypeError("parseJson() requires a string", location, code="E2805")
    try:
        # json.loads and json_to_echo both recurse; a JSON bomb of nested
        # arrays/objects raises RecursionError instead of JSONDecodeError.
        parsed = json_to_echo(json.loads(text), location)
        _reject_deep_json(parsed, location)
        return parsed
    except json.JSONDecodeError as exc:
        raise EchoRuntimeError(f"Invalid JSON: {exc.msg}", location, code="E2805") from exc
    except RecursionError as exc:
        raise EchoRuntimeError("JSON is nested too deeply", location, code="E2805") from exc
    except ValueError as exc:
        # json.loads raises ValueError (not JSONDecodeError) when an integer
        # has more digits than sys.get_int_max_str_digits() (default 4300).
        raise EchoRuntimeError("JSON number is too large", location, code="E2805") from exc


def write_json(value: object, location: SourceLocation | None = None) -> str:
    try:
        return json.dumps(echo_to_json(value, location), ensure_ascii=False, allow_nan=False)
    except RecursionError as exc:
        raise EchoRuntimeError(
            "Cannot write a value nested too deeply as JSON",
            location,
            code="E2806",
        ) from exc
    except (TypeError, ValueError) as exc:
        raise EchoRuntimeError("Cannot write value as JSON", location, code="E2806") from exc


def _reject_deep_json(value: object, location: SourceLocation | None, depth: int = 0) -> None:
    if depth > 200:
        raise EchoRuntimeError("JSON is nested too deeply", location, code="E2805")
    if isinstance(value, list):
        for item in value:
            _reject_deep_json(item, location, depth + 1)
    elif isinstance(value, dict):
        for item in value.values():
            _reject_deep_json(item, location, depth + 1)


def json_to_echo(raw: object, location: SourceLocation | None = None) -> object:
    if raw is None or isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return as_unicode_text(raw, location)
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    if isinstance(raw, float):
        if not math.isfinite(raw):
            raise EchoRuntimeError("JSON number must be finite", location, code="E2806")
        # Keep IEEE floats as floats. json.loads("1") is already an int;
        # json.loads("1.0") / "1e23" are floats. Converting integer-valued
        # floats with int() turned 1e23 into 99999999999999991611392 and
        # made parseJson("20.0") / 8 use truncated integer division.
        return raw
    if isinstance(raw, list):
        return [json_to_echo(item, location) for item in raw]
    if isinstance(raw, dict):
        result = {}
        for key, item in raw.items():
            if not isinstance(key, str):
                raise EchoRuntimeError("JSON object keys must be strings", location, code="E2806")
            result[as_unicode_text(key, location)] = json_to_echo(item, location)
        return result
    raise EchoRuntimeError("Unsupported JSON value", location, code="E2806")


def echo_to_json(
    value: object,
    location: SourceLocation | None = None,
    seen: set[int] | None = None,
    depth: int = 0,
) -> object:
    if depth > 200:
        raise EchoRuntimeError(
            "Cannot write a value nested too deeply as JSON",
            location,
            code="E2806",
        )
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise EchoRuntimeError("Cannot write non-finite float as JSON", location, code="E2806")
        return value
    if isinstance(value, (list, dict)):
        ident = id(value)
        tracking = set() if seen is None else seen
        if ident in tracking:
            raise EchoRuntimeError("Cannot write cyclic value as JSON", location, code="E2806")
        tracking.add(ident)
        try:
            if isinstance(value, list):
                return [echo_to_json(item, location, tracking, depth + 1) for item in value]
            return {str(key): echo_to_json(item, location, tracking, depth + 1) for key, item in value.items()}
        finally:
            tracking.remove(ident)
    from echo.runtime.values import describe_type

    raise EchoTypeError(
        f"Cannot write {describe_type(value)} as JSON",
        location,
        code="E2806",
    )
