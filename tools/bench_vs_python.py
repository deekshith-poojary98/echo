#!/usr/bin/env python3
"""Compare Echo python / Echo native / CPython on fib + loop microbenches."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

FIB_ECHO = """\
fn fib(n: int) -> int {
  if n <= 1 {
    return n;
  }
  return fib(n - 1) + fib(n - 2);
}
say(fib(30));
"""

FIB_PY = """\
def fib(n):
    if n <= 1:
        return n
    return fib(n - 1) + fib(n - 2)
print(fib(30))
"""

LOOP_ECHO = """\
total = 0;
for i: int in 0...10000000 {
  total += i;
}
say(total);
"""

LOOP_PY = """\
total = 0
for i in range(10000000):
    total += i
print(total)
"""


def _time_cmd(cmd: list[str], *, input_text: str | None = None) -> tuple[float, str, int]:
    start = time.perf_counter()
    proc = subprocess.run(
        cmd,
        input=input_text,
        text=True,
        capture_output=True,
        cwd=ROOT,
    )
    elapsed = time.perf_counter() - start
    out = (proc.stdout or "") + (proc.stderr or "")
    return elapsed, out, proc.returncode


def _write(tmp: Path, name: str, text: str) -> Path:
    path = tmp / name
    path.write_text(text, encoding="utf-8")
    return path


def bench_echo_python(path: Path) -> tuple[float, str, int]:
    return _time_cmd(
        [sys.executable, "-c", f"import sys; sys.path.insert(0, '{ROOT / 'src'}'); from echo.cli.main import main; raise SystemExit(main([{path.as_posix()!r}, '--plain', '--runtime', 'python']))"]
    )


def bench_echo_native(path: Path) -> tuple[float, str, int]:
    return _time_cmd(
        [
            sys.executable,
            "-c",
            (
                f"import sys; sys.path.insert(0, '{ROOT / 'src'}'); "
                f"from echo.cli.main import main; "
                f"raise SystemExit(main([{path.as_posix()!r}, '--plain', '--runtime', 'native']))"
            ),
        ]
    )


def bench_cpython(path: Path) -> tuple[float, str, int]:
    return _time_cmd([sys.executable, str(path)])


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        fib_echo = _write(tmp, "fib.echo", FIB_ECHO)
        fib_py = _write(tmp, "fib.py", FIB_PY)
        loop_echo = _write(tmp, "loop.echo", LOOP_ECHO)
        loop_py = _write(tmp, "loop.py", LOOP_PY)

        rows = []
        for label, echo_path, py_path in (
            ("fib(30)", fib_echo, fib_py),
            ("loop 1e7", loop_echo, loop_py),
        ):
            py_t, py_out, py_code = bench_cpython(py_path)
            echo_py_t, echo_py_out, echo_py_code = bench_echo_python(echo_path)
            echo_nat_t, echo_nat_out, echo_nat_code = bench_echo_native(echo_path)
            rows.append(
                {
                    "label": label,
                    "cpython": (py_t, py_code, py_out.strip().splitlines()[-1:] or [""]),
                    "echo_python": (echo_py_t, echo_py_code, echo_py_out.strip().splitlines()[-1:] or [""]),
                    "echo_native": (echo_nat_t, echo_nat_code, echo_nat_out.strip().splitlines()[-1:] or [""]),
                }
            )

    print("bench_vs_python (wall seconds)")
    print(f"{'bench':<12} {'cpython':>10} {'echo_py':>10} {'echo_native':>12} {'native<py?':>10}")
    for row in rows:
        c_t, c_code, _ = row["cpython"]
        e_t, e_code, _ = row["echo_python"]
        n_t, n_code, n_out = row["echo_native"]
        ok = n_code == 0 and n_t < c_t
        print(
            f"{row['label']:<12} {c_t:10.3f} {e_t:10.3f} {n_t:12.3f} {'YES' if ok else 'no':>10}"
            f"  (native exit {n_code})"
        )
        if n_code != 0:
            print("  native output:", row["echo_native"][2])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
