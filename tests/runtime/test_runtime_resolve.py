"""Default runtime resolution (auto → native when available)."""

from __future__ import annotations

from echo.runtime.native import native_available, resolve_runtime


def test_resolve_explicit():
    assert resolve_runtime("python") == "python"
    assert resolve_runtime("native") == "native"


def test_resolve_auto_matches_availability():
    expected = "native" if native_available() else "python"
    assert resolve_runtime("auto") == expected
    assert resolve_runtime(None) == expected
