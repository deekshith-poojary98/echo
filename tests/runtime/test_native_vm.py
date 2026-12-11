"""Native VM smoke tests. Full parity matrix: test_native_conformance.py."""

from __future__ import annotations

import pytest

from echo.runtime.host import Host
from helpers import run_echo

pytestmark = [
    pytest.mark.native,
    pytest.mark.skipif(
        __import__("importlib").util.find_spec("echo_vm") is None,
        reason="echo_vm extension not built",
    ),
]


def test_native_smoke_fib_and_loop():
    host = Host(require_std=True)
    fib = run_echo(
        """
fn fib(n: int) -> int {
  if n <= 1 { return n; }
  return fib(n - 1) + fib(n - 2);
}
say(fib(10));
""",
        host=host,
        runtime="native",
    )
    assert fib.exit_code == 0
    assert fib.output.strip() == "55"

    loop = run_echo(
        """
total = 0;
for i: int in 0...1000 {
  total += i;
}
say(total);
""",
        host=host,
        runtime="native",
    )
    assert loop.exit_code == 0
    assert loop.output.strip() == "499500"
