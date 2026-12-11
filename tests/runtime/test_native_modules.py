"""Native VM multi-module linking."""

from __future__ import annotations

from pathlib import Path

import pytest

from echo.runtime.host import Host
from echo.runtime.native import run_native_path

REPO = Path(__file__).resolve().parents[2]

pytestmark = [
    pytest.mark.native,
    pytest.mark.skipif(
        __import__("importlib").util.find_spec("echo_vm") is None,
        reason="echo_vm extension not built",
    ),
]


def test_modules_demo_native():
    app = REPO / "examples" / "modules_demo" / "app.echo"
    host = Host(require_std=True)
    code, output = run_native_path(app, host=host, capture=True)
    assert code == 0
    assert output.strip() == "2+3 = 5\n6^2 = 36\nstd ready: true"