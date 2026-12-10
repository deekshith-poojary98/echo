"""textDocument/signatureHelp — builtin call signatures (X7)."""

from __future__ import annotations

from echo.frontend.lexer import Lexer
from echo.frontend.tokens import Token, TokenType
from echo.lsp.protocol import lsp_to_echo_position
from echo.runtime.builtin_types import builtin_fn_type
from echo.runtime.builtins import BUILTIN_PARAMS, STANDALONE_PARAMS, builtin_names
from echo.runtime.values import format_type


def _before(token: Token, line: int, column: int) -> bool:
    return token.line < line or (token.line == line and token.column < column)


def _tokens(text: str, filename: str) -> list[Token] | None:
    try:
        return Lexer().tokenize(text, filename=filename)
    except Exception:  # noqa: BLE001 — signature help is best-effort
        return None


def _call_at(tokens: list[Token], line: int, column: int) -> tuple[str, int, bool] | None:
    """Return (callee_name, active_parameter, is_method) if the cursor is inside a call."""
    open_stack: list[int] = []
    for index, token in enumerate(tokens):
        if token.type == TokenType.EOF:
            break
        if not _before(token, line, column):
            break
        if token.type == TokenType.LEFT_PAREN:
            open_stack.append(index)
        elif token.type == TokenType.RIGHT_PAREN and open_stack:
            open_stack.pop()

    if not open_stack:
        return None

    open_index = open_stack[-1]
    callee_index = open_index - 1
    while callee_index >= 0 and tokens[callee_index].type == TokenType.COMMENT:
        callee_index -= 1
    if callee_index < 0 or tokens[callee_index].type != TokenType.IDENTIFIER:
        return None
    name = tokens[callee_index].lexeme
    is_method = callee_index >= 1 and tokens[callee_index - 1].type == TokenType.DOT

    active = 0
    depth = 0
    for token in tokens[open_index + 1 :]:
        if not _before(token, line, column):
            break
        if token.type == TokenType.LEFT_PAREN:
            depth += 1
        elif token.type == TokenType.RIGHT_PAREN:
            if depth == 0:
                break
            depth -= 1
        elif token.type == TokenType.COMMA and depth == 0:
            active += 1
    return name, active, is_method


def signature_help_at(uri: str, text: str, line: int, character: int) -> dict | None:
    """Return an LSP SignatureHelp for a builtin call at the 0-based position, or None."""
    echo_line, echo_col = lsp_to_echo_position(line, character)
    tokens = _tokens(text, uri or "<lsp>")
    if tokens is None:
        return None
    found = _call_at(tokens, echo_line, echo_col)
    if found is None:
        return None
    name, active, is_method = found
    if name not in builtin_names():
        return None
    if is_method:
        params = list(BUILTIN_PARAMS.get(name) or [])
    else:
        params = list(STANDALONE_PARAMS.get(name) or BUILTIN_PARAMS.get(name) or [])
    signature = format_type(builtin_fn_type(name))
    if params:
        label = f"{name}({', '.join(params)})"
        parameters = [{"label": param} for param in params]
    else:
        label = f"{name}: {signature}"
        parameters = []
    active_parameter = min(active, max(len(parameters) - 1, 0)) if parameters else 0
    return {
        "signatures": [
            {
                "label": label,
                "documentation": f"builtin `{name}` — `{signature}`",
                "parameters": parameters,
            }
        ],
        "activeSignature": 0,
        "activeParameter": active_parameter,
    }
