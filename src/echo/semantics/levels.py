"""Staged language levels for `elang --level 1..4` (learnability X4)."""

from __future__ import annotations

# Feature → minimum level (1..4). Absent from this map ⇒ full language only (no --level).
FEATURE_MIN_LEVEL: dict[str, int] = {
    "if": 2,
    "loop": 2,
    "switch": 2,
    "function": 3,
    "list": 3,
    "hash": 3,
    "module": 4,
}

FULL_ONLY_FEATURES = frozenset(
    {
        "class",
        "interface",
        "union",
        "exact",
        "property",
    }
)

FEATURE_HINTS: dict[str, str] = {
    "if": "if / else unlocks at --level 2",
    "loop": "for / foreach / while unlock at --level 2",
    "switch": "switch unlocks at --level 2",
    "function": "fn / lambdas unlock at --level 3",
    "list": "list literals unlock at --level 3",
    "hash": "hash literals unlock at --level 3",
    "module": "import / export unlock at --level 4",
    "class": "class is available only without --level (full language)",
    "interface": "interface is available only without --level (full language)",
    "union": "union types (T | U) are available only without --level",
    "exact": "exact { ... } is available only without --level",
    "property": "get / set properties are available only without --level",
}


def feature_allowed(level: int | None, feature: str) -> bool:
    """Return True if `feature` is allowed at the given language level.

    ``level is None`` means the full language (CLI default).
    """
    if level is None:
        return True
    if feature in FULL_ONLY_FEATURES:
        return False
    minimum = FEATURE_MIN_LEVEL.get(feature)
    if minimum is None:
        return True
    return level >= minimum


def feature_help(feature: str) -> str:
    return FEATURE_HINTS.get(feature, f"'{feature}' is not available at this language level")
