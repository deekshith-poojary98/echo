"""textDocument/completion — scope names, prelude builtins, keywords (X7 thin)."""

from __future__ import annotations

from echo.frontend.lexer import Lexer
from echo.frontend.parser import Parser
from echo.frontend.tokens import KEYWORDS, TokenType
from echo.lsp.protocol import lsp_to_echo_position
from echo.runtime.builtins import prelude_builtin_names
from echo.runtime.host import Host
from echo.semantics.analyzer import SemanticAnalyzer

# LSP CompletionItemKind
_KIND_KEYWORD = 14
_KIND_FUNCTION = 3
_KIND_VARIABLE = 6


def _prefix_at(text: str, line: int, column: int) -> str:
    """Return the identifier prefix ending at the Echo 1-based (line, column)."""
    lines = text.splitlines()
    if line < 1 or line > len(lines):
        return ""
    row = lines[line - 1]
    # column is 1-based caret; take chars before caret
    index = max(0, min(column - 1, len(row)))
    start = index
    while start > 0 and (row[start - 1].isalnum() or row[start - 1] == "_"):
        start -= 1
    return row[start:index]


def _completion_sources(text: str) -> list[str]:
    """Full buffer, then buffer without the incomplete last line (best-effort)."""
    sources = [text]
    lines = text.splitlines()
    if len(lines) >= 2:
        sources.append("\n".join(lines[:-1]) + "\n")
    return sources


def _scope_names(text: str, filename: str, host: Host) -> set[str]:
    names: set[str] = set()
    for candidate in _completion_sources(text):
        try:
            tokens = Lexer().tokenize(candidate, filename=filename)
            program = Parser(tokens).parse()
            scope = SemanticAnalyzer.prelude_scope(program.location, host)
            SemanticAnalyzer(language_level=host.language_level).analyze(program, scope=scope)
            names.update(scope.known_names())
            return names
        except Exception:  # noqa: BLE001 — completion is best-effort
            continue
    return names

def completions_at(
    uri: str,
    text: str,
    line: int,
    character: int,
    *,
    host: Host | None = None,
) -> list[dict]:
    """Return LSP CompletionItems for the 0-based position."""
    host = host or Host()
    echo_line, echo_col = lsp_to_echo_position(line, character)
    prefix = _prefix_at(text, echo_line, echo_col)
    filename = uri or "<lsp>"

    items: dict[str, dict] = {}

    for name in KEYWORDS:
        if name.startswith(prefix):
            items[name] = {"label": name, "kind": _KIND_KEYWORD}

    for name in prelude_builtin_names(require_std=host.require_std):
        if name.startswith(prefix):
            items[name] = {"label": name, "kind": _KIND_FUNCTION}

    for name in _scope_names(text, filename, host):
        if not name.startswith(prefix):
            continue
        if name in items:
            continue
        items[name] = {"label": name, "kind": _KIND_VARIABLE}

    return [items[key] for key in sorted(items)]
