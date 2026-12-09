#!/usr/bin/env python3
"""Thin cProfile harness for Echo microbenches (learnability X6).

Usage:
  PYTHONPATH=src python tools/profile_echo.py
  PYTHONPATH=src python tools/profile_echo.py --bench fib
"""

from __future__ import annotations

import argparse
import cProfile
import pstats
from io import StringIO

from echo.cli.main import run_source
from echo.runtime.host import Host

BENCHES: dict[str, str] = {
    "fib": """
fn fib(n: int) -> int {
    if n < 2 { return n; }
    return fib(n - 1) + fib(n - 2);
}
say(fib(22));
""",
    "list_loop": """
xs = [];
i = 0;
while i < 5000 {
    xs.push(i);
    i = i + 1;
}
say(xs.length());
""",
    "method_calls": """
s = "abcdefghijklmnopqrstuvwxyz";
i = 0;
acc = 0;
while i < 2000 {
    acc = acc + s.length();
    i = i + 1;
}
say(acc);
""",
}


def run_bench(name: str) -> None:
    source = BENCHES[name]
    host = Host(require_std=True)
    run_source(source, filename=f"<bench:{name}>", plain=True, host=host)


def main() -> int:
    parser = argparse.ArgumentParser(description="Profile Echo microbenches")
    parser.add_argument(
        "--bench",
        choices=sorted(BENCHES),
        action="append",
        help="Bench to run (default: all)",
    )
    parser.add_argument("--top", type=int, default=20, help="Top N stats lines")
    args = parser.parse_args()
    names = args.bench or sorted(BENCHES)
    for name in names:
        print(f"=== {name} ===")
        profiler = cProfile.Profile()
        profiler.enable()
        run_bench(name)
        profiler.disable()
        stream = StringIO()
        stats = pstats.Stats(profiler, stream=stream).sort_stats("cumulative")
        stats.print_stats(args.top)
        print(stream.getvalue())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
