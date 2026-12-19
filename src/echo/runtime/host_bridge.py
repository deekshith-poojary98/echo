"""Bridge Python Host builtins into the native VM."""

from __future__ import annotations

from echo.errors import EchoError, EchoExit
from echo.runtime.builtins import MUTATING_METHODS
from echo.runtime.host import Host
from echo.runtime.interpreter import CallFrame, Interpreter

# Unique marker so python_api can turn host exit() into a VM exit code
# without re-running the program on the Python walker.
ECHO_EXIT_MARKER = "ECHO_EXIT:"

# Interpreter paths that take a method receiver as `target` (not only args[0]).
_TARGET_RECEIVER = MUTATING_METHODS | frozenset(
    {
        "order",
        "empty",
        "keys",
        "values",
        "pairs",
        "length",
        "map",
        "filter",
        "forEach",
        "find",
        "findIndex",
        "every",
        "some",
        "reduce",
        "flatMap",
        "join",
        "contains",
        "has",
        "slice",
        "split",
        "replace",
        "trim",
        "upperCase",
        "lowerCase",
        "startsWith",
        "endsWith",
        "indexOf",
        "lastIndexOf",
        "clone",
        "reverse",
        "asInt",
        "asFloat",
        "asBool",
        "asString",
        "asIntOr",
        "asFloatOr",
        "type",
        "default",
        "format",
    }
)


def make_host_call(host: Host, filename: str = "<input>"):
    interp = Interpreter(host=host)

    def host_call(name: str, args: list, line: int = 0, column: int = 0):
        from echo.errors import SourceLocation

        location = SourceLocation(int(line) or 1, int(column) or 1, filename)
        args = list(args)
        name, _, frame_name = name.partition("@")
        if frame_name:
            interp._frames.append(CallFrame(frame_name, location))
        # Native compiles both `xs.pull()` and `pull(xs)` as HOST_CALL with
        # receiver/first arg leading. Prefer method-style target so mutating
        # builtins see a real receiver.
        try:
            if args and name in _TARGET_RECEIVER:
                return interp._invoke_builtin_values(name, args[0], args[1:], location)
            return interp._invoke_builtin_values(name, None, args, location)
        except EchoExit as exc:
            raise RuntimeError(f"{ECHO_EXIT_MARKER}{exc.code}") from exc
        except EchoError as exc:
            # The VM only sees "host call failed"; native.py re-raises the
            # original diagnostic (code, message and location intact).
            if host_call.last_error is None:
                host_call.last_error = exc
            raise
        finally:
            if frame_name:
                interp._frames.pop()

    host_call.last_error = None
    return host_call


__all__ = ["ECHO_EXIT_MARKER", "make_host_call"]
