"""Bridge Python Host builtins into the native VM."""

from __future__ import annotations

from echo.runtime.builtins import MUTATING_METHODS
from echo.runtime.host import Host
from echo.runtime.interpreter import Interpreter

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


def make_host_call(host: Host):
    interp = Interpreter(host=host)

    def host_call(name: str, args: list):
        args = list(args)
        # Native compiles both `xs.pull()` and `pull(xs)` as HOST_CALL with
        # receiver/first arg leading. Prefer method-style target so mutating
        # builtins see a real receiver.
        if args and name in _TARGET_RECEIVER:
            return interp._invoke_builtin_values(name, args[0], args[1:], None)
        return interp._invoke_builtin_values(name, None, args, None)

    return host_call


__all__ = ["make_host_call"]
