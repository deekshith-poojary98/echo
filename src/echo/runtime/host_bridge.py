"""Bridge Python Host builtins into the native VM."""

from __future__ import annotations

from echo.runtime.host import Host
from echo.runtime.interpreter import Interpreter


def make_host_call(host: Host):
    interp = Interpreter(host=host)

    def host_call(name: str, args: list):
        return interp._invoke_builtin_values(name, None, list(args), None)

    return host_call


__all__ = ["make_host_call"]