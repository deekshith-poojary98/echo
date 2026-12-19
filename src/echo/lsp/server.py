from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from typing import BinaryIO

from echo import __version__
from echo.lsp.completion import completions_at
from echo.lsp.diagnostics import collect_diagnostics
from echo.lsp.definition import definition_at
from echo.lsp.hover import hover_at
from echo.lsp.signature_help import signature_help_at
from echo.lsp.protocol import line_text, range_to_utf16, uri_to_path, utf16_to_codepoint
from echo.runtime.host import Host


class InvalidParams(Exception):
    """Request parameters have the wrong shape or types (JSON-RPC -32602)."""


class _Skip:
    """Marker for a frame that was answered or ignored; the server keeps running."""


_SKIP = _Skip()


@dataclass
class LspServer:
    """Minimal stdio JSON-RPC language server (initialize, diagnostics, hover)."""

    stdin: BinaryIO
    stdout: BinaryIO
    host: Host = field(default_factory=Host)
    documents: dict[str, str] = field(default_factory=dict)
    _shutdown: bool = False
    _exit_code: int = 0

    def run(self) -> int:
        while True:
            message = self._read_message()
            if message is None:
                return self._exit_code
            if isinstance(message, _Skip):
                continue
            self._handle(message)
            if message.get("method") == "exit":
                return self._exit_code

    def _read_message(self) -> dict | _Skip | None:
        """Read one framed message; None means the input stream ended."""
        headers: dict[str, str] = {}
        while True:
            line = self.stdin.readline()
            if not line:
                return None
            if line in (b"\r\n", b"\n"):
                break
            text = line.decode("utf-8", errors="replace").strip()
            if ":" in text:
                key, value = text.split(":", 1)
                headers[key.strip().lower()] = value.strip()
        try:
            length = int(headers.get("content-length", "0"))
        except ValueError:
            length = 0
        if length <= 0:
            # A header block without a usable Content-Length is a bad frame, not end of input.
            self._log("ignoring message without a valid Content-Length header")
            return _SKIP
        body = self.stdin.read(length)
        if not body:
            return None
        try:
            message = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            self._write_error(None, -32700, f"Parse error: {error}")
            return _SKIP
        if not isinstance(message, dict):
            self._write_error(None, -32600, "Invalid Request: expected a JSON object")
            return _SKIP
        return message

    @staticmethod
    def _log(text: str) -> None:
        print(f"echo-lsp: {text}", file=sys.stderr, flush=True)

    def _write_error(self, request_id: object, code: int, message: str) -> None:
        self._write_message(
            {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}
        )

    def _handle(self, message: dict) -> None:
        """Dispatch one message; a failing handler must never take the server down."""
        request_id = message.get("id")
        try:
            self._dispatch(message)
        except InvalidParams as error:
            self._fail(request_id, message, -32602, f"Invalid params: {error}")
        except Exception as error:  # noqa: BLE001 - keep the editor session alive
            self._fail(request_id, message, -32603, f"Internal error: {type(error).__name__}: {error}")

    def _fail(self, request_id: object, message: dict, code: int, text: str) -> None:
        method = message.get("method")
        if request_id is not None:
            self._write_error(request_id, code, text)
        else:
            self._log(f"{method}: {text}")

    def _write_message(self, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        header = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii")
        self.stdout.write(header + raw)
        self.stdout.flush()

    def _reply(self, request_id: object, result: object) -> None:
        self._write_message({"jsonrpc": "2.0", "id": request_id, "result": result})

    def _notify(self, method: str, params: dict) -> None:
        self._write_message({"jsonrpc": "2.0", "method": method, "params": params})

    def _dispatch(self, message: dict) -> None:
        method = message.get("method")
        request_id = message.get("id")
        params = message.get("params") or {}
        if not isinstance(params, dict):
            raise InvalidParams("params must be an object")

        if method == "initialize":
            self._reply(
                request_id,
                {
                    "capabilities": {
                        "textDocumentSync": {
                            "openClose": True,
                            "change": 1,  # Full
                        },
                        "hoverProvider": True,
                        "definitionProvider": True,
                        "completionProvider": {
                            "triggerCharacters": ["."],
                            "resolveProvider": False,
                        },
                        "signatureHelpProvider": {
                            "triggerCharacters": ["(", ","],
                        },
                    },
                    "serverInfo": {"name": "echo-lsp", "version": __version__},
                },
            )
            return
        if method == "initialized":
            return
        if method == "shutdown":
            self._shutdown = True
            self._reply(request_id, None)
            return
        if method == "exit":
            self._exit_code = 0 if self._shutdown else 1
            return
        if method == "textDocument/didOpen":
            self._did_open(params)
            return
        if method == "textDocument/didChange":
            self._did_change(params)
            return
        if method == "textDocument/didClose":
            self._did_close(params)
            return
        if method == "textDocument/hover":
            self._hover(request_id, params)
            return
        if method == "textDocument/definition":
            self._definition(request_id, params)
            return
        if method == "textDocument/completion":
            self._completion(request_id, params)
            return
        if method == "textDocument/signatureHelp":
            self._signature_help(request_id, params)
            return
        if request_id is not None:
            self._write_error(request_id, -32601, f"Method not found: {method}")

    def _publish(self, uri: str, text: str) -> None:
        diagnostics = collect_diagnostics(uri, text, host=self.host)
        # The analysis code counts code points; LSP clients count UTF-16 code units.
        for diagnostic in diagnostics:
            diagnostic["range"] = range_to_utf16(diagnostic["range"], text)
        self._notify(
            "textDocument/publishDiagnostics",
            {"uri": uri, "diagnostics": diagnostics},
        )

    def _did_open(self, params: dict) -> None:
        uri = _document_uri(params)
        text = (params.get("textDocument") or {}).get("text") or ""
        if not isinstance(text, str):
            raise InvalidParams("textDocument.text must be a string")
        self.documents[uri] = text
        self._publish(uri, text)

    def _did_change(self, params: dict) -> None:
        uri = _document_uri(params)
        changes = params.get("contentChanges") or []
        if not isinstance(changes, list):
            raise InvalidParams("contentChanges must be a list")
        if not changes:
            return
        # Full document sync only.
        last = changes[-1]
        if not isinstance(last, dict):
            raise InvalidParams("contentChanges entries must be objects")
        text = last.get("text")
        if text is None:
            return
        if not isinstance(text, str):
            raise InvalidParams("contentChanges text must be a string")
        self.documents[uri] = text
        self._publish(uri, text)

    def _did_close(self, params: dict) -> None:
        uri = _document_uri(params)
        self.documents.pop(uri, None)
        self._notify("textDocument/publishDiagnostics", {"uri": uri, "diagnostics": []})

    def _hover(self, request_id: object, params: dict) -> None:
        uri = _document_uri(params)
        line, character = _position(params)
        text = self.documents.get(uri, "")
        character = utf16_to_codepoint(line_text(text, line), character)
        result = hover_at(
            uri,
            text,
            line,
            character,
        )
        self._reply(request_id, result)

    def _definition(self, request_id: object, params: dict) -> None:
        uri = _document_uri(params)
        line, character = _position(params)
        text = self.documents.get(uri, "")
        character = utf16_to_codepoint(line_text(text, line), character)
        result = definition_at(
            uri,
            text,
            line,
            character,
        )
        for location in result:
            location["range"] = range_to_utf16(location["range"], self._text_of(location["uri"], uri, text))
        self._reply(request_id, result)

    def _text_of(self, target_uri: str, current_uri: str, current_text: str) -> str:
        """Source text of `target_uri`, used to convert its columns to UTF-16."""
        if target_uri == current_uri:
            return current_text
        if target_uri in self.documents:
            return self.documents[target_uri]
        path = uri_to_path(target_uri)
        try:
            with open(path, encoding="utf-8") as handle:
                return handle.read()
        except (OSError, TypeError, ValueError):
            return ""

    def _completion(self, request_id: object, params: dict) -> None:
        uri = _document_uri(params)
        line, character = _position(params)
        text = self.documents.get(uri, "")
        character = utf16_to_codepoint(line_text(text, line), character)
        result = completions_at(
            uri,
            text,
            line,
            character,
            host=self.host,
        )
        self._reply(request_id, result)

    def _signature_help(self, request_id: object, params: dict) -> None:
        uri = _document_uri(params)
        line, character = _position(params)
        text = self.documents.get(uri, "")
        character = utf16_to_codepoint(line_text(text, line), character)
        result = signature_help_at(
            uri,
            text,
            line,
            character,
        )
        self._reply(request_id, result)


def _document_uri(params: dict) -> str:
    doc = params.get("textDocument") or {}
    if not isinstance(doc, dict):
        raise InvalidParams("textDocument must be an object")
    uri = doc.get("uri") or ""
    if not isinstance(uri, str):
        raise InvalidParams("textDocument.uri must be a string")
    return uri


def _position(params: dict) -> tuple[int, int]:
    position = params.get("position") or {}
    if not isinstance(position, dict):
        raise InvalidParams("position must be an object")
    values = []
    for key in ("line", "character"):
        value = position.get(key, 0)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise InvalidParams(f"position.{key} must be a non-negative integer")
        values.append(value)
    return values[0], values[1]


def run_stdio(
    *,
    stdin: BinaryIO | None = None,
    stdout: BinaryIO | None = None,
    host: Host | None = None,
) -> int:
    server = LspServer(
        stdin=stdin or sys.stdin.buffer,
        stdout=stdout or sys.stdout.buffer,
        host=host or Host(),
    )
    return server.run()


def exchange(
    messages: list[dict],
    *,
    host: Host | None = None,
) -> list[dict]:
    """Drive the server with in-memory messages; return all outbound payloads (tests)."""
    from io import BytesIO

    def encode(msg: dict) -> bytes:
        raw = json.dumps(msg, ensure_ascii=False).encode("utf-8")
        return f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw

    inbound = b"".join(encode(message) for message in messages)
    # Always end with exit so the loop terminates.
    if not messages or messages[-1].get("method") != "exit":
        inbound += encode({"jsonrpc": "2.0", "method": "exit"})

    stdin = BytesIO(inbound)
    stdout = BytesIO()
    server = LspServer(stdin=stdin, stdout=stdout, host=host or Host())
    server.run()
    return _decode_stream(stdout.getvalue())


def _decode_stream(data: bytes) -> list[dict]:
    messages: list[dict] = []
    offset = 0
    while offset < len(data):
        header_end = data.find(b"\r\n\r\n", offset)
        if header_end < 0:
            break
        header = data[offset:header_end].decode("ascii", errors="replace")
        length = 0
        for line in header.split("\r\n"):
            if line.lower().startswith("content-length:"):
                length = int(line.split(":", 1)[1].strip())
        body_start = header_end + 4
        body = data[body_start : body_start + length]
        messages.append(json.loads(body.decode("utf-8")))
        offset = body_start + length
    return messages
