"""Tk-free helpers for the IDE file explorer."""

from __future__ import annotations

from pathlib import Path

IGNORED_NAMES = frozenset({"__pycache__", "node_modules"})
MAX_ENTRIES = 2000
MAX_OPEN_BYTES = 5 * 1024 * 1024


def list_directory(directory: Path) -> list[Path]:
    """Visible entries of ``directory``: folders first, then files, each A–Z.

    Dotfiles and common build directories are hidden. Unreadable folders give an
    empty list; the result is capped so huge directories cannot freeze the UI.
    """
    try:
        entries = [
            entry
            for entry in directory.iterdir()
            if not entry.name.startswith(".") and entry.name not in IGNORED_NAMES
        ]
    except OSError:
        return []

    def sort_key(entry: Path) -> tuple[int, str]:
        try:
            is_dir = entry.is_dir()
        except OSError:
            is_dir = False
        return (0 if is_dir else 1, entry.name.lower())

    entries.sort(key=sort_key)
    return entries[:MAX_ENTRIES]


def new_file_path(directory: Path, name: str) -> Path:
    """Validate a user-typed file name and return its path inside ``directory``.

    A name without an extension gets ``.echo``. Raises ``ValueError`` with a
    message suitable for showing to the user.
    """
    name = name.strip()
    if not name:
        raise ValueError("Enter a file name.")
    if name in (".", "..") or "/" in name or "\\" in name or "\0" in name:
        raise ValueError("A file name cannot contain slashes.")
    if Path(name).suffix == "":
        name += ".echo"
    path = directory / name
    if path.exists():
        raise ValueError(f"{name} already exists.")
    return path


def is_inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
    except (ValueError, OSError):
        return False
    return True
