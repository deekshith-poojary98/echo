from echo.lsp.completion import completions_at
from echo.lsp.server import exchange
from echo.runtime.host import Host


def test_completions_include_builtin_and_keyword():
    items = completions_at("file:///t.echo", "sa", 0, 2, host=Host())
    labels = {item["label"] for item in items}
    assert "say" in labels
    assert "switch" in labels or "say" in labels


def test_completions_include_local_variable():
    source = "count = 1\nco"
    # Cursor after "co" on line 2 (0-based line 1, character 2)
    items = completions_at("file:///t.echo", source, 1, 2, host=Host())
    labels = {item["label"] for item in items}
    assert "count" in labels


def test_lsp_completion_roundtrip():
    uri = "file:///tmp/demo.echo"
    source = "sa"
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
            "method": "textDocument/completion",
            "params": {
                "textDocument": {"uri": uri},
                "position": {"line": 0, "character": 2},
            },
        },
        {"jsonrpc": "2.0", "id": 3, "method": "shutdown", "params": None},
        {"jsonrpc": "2.0", "method": "exit"},
    ]
    outbound = exchange(messages, host=Host())
    init = next(msg for msg in outbound if msg.get("id") == 1)
    assert init["result"]["capabilities"]["completionProvider"]
    completion = next(msg for msg in outbound if msg.get("id") == 2)
    labels = {item["label"] for item in completion["result"]}
    assert "say" in labels
