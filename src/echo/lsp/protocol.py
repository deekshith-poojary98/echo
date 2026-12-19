from __future__ import annotations

from urllib.parse import unquote, urlparse
from urllib.request import url2pathname


def uri_to_path(uri: str) -> str | None:
    if not uri:
        return None
    if uri.startswith("file:"):
        parsed = urlparse(uri)
        path = url2pathname(unquote(parsed.path))
        # url2pathname on Unix keeps a leading slash; on Windows may add drive.
        return path or None
    return uri


def path_to_uri(path: str) -> str:
    from pathlib import Path

    return Path(path).expanduser().resolve().as_uri()


def line_text(text: str, line: int) -> str:
    """The 0-based `line` of `text` (empty when out of range)."""
    lines = text.split("\n")
    return lines[line] if 0 <= line < len(lines) else ""


def utf16_to_codepoint(row: str, units: int) -> int:
    """Convert an LSP column (UTF-16 code units) to a code-point column within `row`."""
    consumed = 0
    for index, char in enumerate(row):
        if consumed >= units:
            return index
        consumed += 2 if ord(char) > 0xFFFF else 1
    return len(row) + max(units - consumed, 0)


def codepoint_to_utf16(row: str, column: int) -> int:
    """Convert a code-point column within `row` to an LSP column (UTF-16 code units)."""
    prefix = row[:column]
    return sum(2 if ord(char) > 0xFFFF else 1 for char in prefix) + max(column - len(row), 0)


def range_to_utf16(range_: dict, text: str) -> dict:
    """Re-express a code-point `range` produced by the analysis code in UTF-16 columns."""
    result = {}
    for key in ("start", "end"):
        position = range_[key]
        row = line_text(text, position["line"])
        result[key] = {
            "line": position["line"],
            "character": codepoint_to_utf16(row, position["character"]),
        }
    return result


def echo_to_lsp_position(line: int, column: int) -> dict[str, int]:
    """Echo SourceLocation is 1-based; LSP Position is 0-based."""
    return {"line": max(line - 1, 0), "character": max(column - 1, 0)}


def lsp_to_echo_position(line: int, character: int) -> tuple[int, int]:
    return line + 1, character + 1
