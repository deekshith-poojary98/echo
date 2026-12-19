"""Child-process entry point for IDE runs.

Usage: ``python -m echo.ide.child SOURCE_FILE FILENAME [PATH]``

The IDE runs each program in its own process so Stop can terminate it and the
program's ``ask()`` / ``readLine()`` read from a pipe the IDE writes to.
"""

from __future__ import annotations

import sys
from pathlib import Path

from echo.ide.runner import run_source


def _passthrough(stream):
    def write(text: str) -> None:
        stream.write(text)
        stream.flush()

    return write


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print("usage: python -m echo.ide.child SOURCE_FILE FILENAME [PATH]", file=sys.stderr)
        return 2
    # The IDE decodes pipes as UTF-8 with "\n" line endings on every platform.
    sys.stdin.reconfigure(encoding="utf-8")
    for stream in (sys.__stdout__, sys.__stderr__):
        stream.reconfigure(encoding="utf-8", newline="\n")
    source = Path(argv[0]).read_text(encoding="utf-8")
    path = Path(argv[2]) if len(argv) == 3 else None
    result = run_source(
        source,
        filename=argv[1],
        path=path,
        stdin=sys.stdin,
        on_stdout=_passthrough(sys.__stdout__),
        on_stderr=_passthrough(sys.__stderr__),
    )
    return result.exit_code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
