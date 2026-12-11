#!/usr/bin/env python3
"""Release gate for opt-in native runtime (3.0).

Requires a built echo_vm extension. Exits non-zero on failure.

  maturin develop -m crates/echo-vm/Cargo.toml --features python --release
  python tools/native_release_gate.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    try:
        import echo_vm  # noqa: F401
    except ImportError:
        print("echo_vm not installed — run maturin develop first", file=sys.stderr)
        return 2

    print("== pytest -m native ==")
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-m", "native", "-q", "--tb=line"],
        cwd=ROOT,
    )
    if r.returncode != 0:
        return r.returncode

    examples = [
        ROOT / "examples" / "modules_demo" / "app.echo",
        ROOT / "examples" / "two_sum.echo",
        ROOT / "examples" / "palindrome_number.echo",
        ROOT / "examples" / "reverse_integer.echo",
    ]
    for path in examples:
        if not path.exists():
            print(f"missing example {path}", file=sys.stderr)
            return 1
        print(f"== native {path.relative_to(ROOT)} ==")
        elang = ROOT / ".venv" / "bin" / "elang"
        cmd = [str(elang) if elang.exists() else "elang", str(path), "--plain", "--runtime", "native"]
        r = subprocess.run(cmd, cwd=ROOT)
        if r.returncode != 0:
            print(f"failed: {path}", file=sys.stderr)
            return r.returncode

    print("native release gate OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
