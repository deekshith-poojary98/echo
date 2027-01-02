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


def test_native_diamond_inits_shared_module_once(tmp_path: Path) -> None:
    (tmp_path / "common.echo").write_text(
        'say("common");\nexport fn ping() { say("ping"); }\n',
        encoding="utf-8",
    )
    (tmp_path / "a.echo").write_text(
        'import ping from "common";\nexport fn a() { ping(); }\n',
        encoding="utf-8",
    )
    (tmp_path / "b.echo").write_text(
        'import ping from "common";\nexport fn b() { ping(); }\n',
        encoding="utf-8",
    )
    (tmp_path / "app.echo").write_text(
        'import a from "a";\nimport b from "b";\na();\nb();\n',
        encoding="utf-8",
    )
    code, output = run_native_path(tmp_path / "app.echo", host=Host(require_std=True), capture=True)
    assert code == 0
    assert output.strip() == "common\nping\nping"
