from echo.lsp.server import exchange
from echo.lsp.signature_help import signature_help_at
from echo.runtime.host import Host


def test_signature_help_inside_replace_call():
    # Cursor after first comma: replace(old, |new)
    source = 'say("x".replace("a", '
    # 0-based: line 0, character at end
    character = len(source)
    result = signature_help_at("file:///t.echo", source, 0, character)
    assert result is not None
    assert result["signatures"][0]["label"].startswith("replace(")
    assert "old" in result["signatures"][0]["label"]
    assert result["activeParameter"] == 1


def test_signature_help_split_first_arg():
    source = "split("
    result = signature_help_at("file:///t.echo", source, 0, len(source))
    assert result is not None
    assert "value" in result["signatures"][0]["label"]
    assert result["activeParameter"] == 0


def test_signature_help_unknown_name_is_none():
    source = "noSuchBuiltin("
    assert signature_help_at("file:///t.echo", source, 0, len(source)) is None


def test_lsp_signature_help_roundtrip():
    uri = "file:///tmp/demo.echo"
    source = "split("
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {
            "jsonrpc": "2.0",
            "method": "textDocument/didOpen",
            "params": {"textDocument": {"uri": uri, "text": source}},
        },
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "textDocument/signatureHelp",
            "params": {
                "textDocument": {"uri": uri},
                "position": {"line": 0, "character": len(source)},
            },
        },
        {"jsonrpc": "2.0", "id": 3, "method": "shutdown", "params": None},
        {"jsonrpc": "2.0", "method": "exit"},
    ]
    outbound = exchange(messages, host=Host())
    init = next(msg for msg in outbound if msg.get("id") == 1)
    assert "signatureHelpProvider" in init["result"]["capabilities"]
    help_msg = next(msg for msg in outbound if msg.get("id") == 2)
    assert help_msg["result"]["signatures"][0]["label"].startswith("split(")
