"""Child-process helpers for IDE runs.

The IDE used to ``Popen`` the runner in the same process group and ``kill()``
only that PID. ``run()`` inside the Echo program then left grandchildren
(``sleep``, compilers, servers) running after Stop or Quit.
"""

from __future__ import annotations

import os
import signal
import subprocess


def popen_kwargs() -> dict[str, object]:
    """Kwargs so the child is a process-group leader we can kill as a tree."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    kwargs: dict[str, object] = {}
    if os.name == "nt":
        flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        kwargs["creationflags"] = flags
    else:
        kwargs["creationflags"] = flags
        kwargs["start_new_session"] = True
    return kwargs


def kill_process_tree(proc: subprocess.Popen[bytes]) -> None:
    """Kill ``proc`` and any processes it spawned (e.g. Echo ``run()``)."""
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                check=False,
            )
            return
        os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        try:
            proc.kill()
        except OSError:
            pass
