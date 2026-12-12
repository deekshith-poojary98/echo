"""Edit-distance suggestions for diagnostics ("Did you mean …?")."""

from __future__ import annotations

import difflib


def did_you_mean(name: str, candidates: list[str] | set[str] | tuple[str, ...], *, n: int = 1) -> str | None:
    """Return a short hint naming the closest candidate, or None."""
    options = [item for item in candidates if item and item != name]
    if not options:
        return None
    cutoff = 0.72 if len(name) > 2 else 0.6
    matches = difflib.get_close_matches(name, options, n=n, cutoff=cutoff)
    # Drop suggestions that only share a short prefix and are otherwise unrelated.
    matches = [
        item
        for item in matches
        if abs(len(item) - len(name)) <= max(3, len(name) // 2)
    ]
    if not matches:
        return None
    if len(matches) == 1:
        return f"Did you mean '{matches[0]}'?"
    quoted = ", ".join(f"'{item}'" for item in matches)
    return f"Did you mean {quoted}?"
