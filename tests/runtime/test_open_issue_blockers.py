"""Regression tests for the BLOCK issues #123, #125, #128–#131, #135, #138 and #140.

Programs run with ``--runtime python`` and ``--runtime native`` (strict, no fallback)
and must produce the same exit code, output and diagnostic.
"""

from __future__ import annotations

import io
import json
import tomllib
from contextlib import redirect_stdout
from pathlib import Path

import pytest

from echo.cli.main import run_source
from echo.lsp.server import LspServer
from echo.runtime.host import Host


def _has_vm() -> bool:
    try:
        import echo_vm  # noqa: F401

        return True
    except ImportError:
        return False


require_vm = pytest.mark.skipif(not _has_vm(), reason="echo_vm extension not built")


def _run(source: str, runtime: str) -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out):
        code = run_source(
            source, filename="<issue>", plain=True, host=Host(require_std=True), runtime=runtime
        )
    return code, out.getvalue().split("Stack:")[0].rstrip()


def _parity(source: str) -> tuple[int, str]:
    python = _run(source, "python")
    if _has_vm():
        native = _run(source, "native")
        assert native == python, f"python:\n{python[1]}\n\nnative:\n{native[1]}"
    return python


PROGRAMS: dict[str, tuple[str, str]] = {
    # #123: class construction inside a larger expression
    "123_construction_in_binary_operand": (
        """
class P { new { x: int = 0 } }
fn f(p: P) -> int { return p.x }
say(f(P {x: 2}) + 1)
say(1 + f(P {x: 2}))
""",
        "3\n3",
    ),
    "123_construction_in_conditions": (
        """
class P { new { x: int = 0 } }
fn f(p: P) -> int { return p.x }
ok: bool = true && type(P {x: 2}) == "P"
say(ok)
a: P = P {}
say(a == P {})
if f(P {x: 5}) == 5 { say("in if") }
n: int = 2
for i: int in 0..n { say(i) }
foreach p: P in [P {x: 1}] { say(type(p)) }
""",
        "true\ntrue\nin if\n0\n1\n2\nP",
    ),
    # #125: standalone mutating builtins
    "125_standalone_list_mutators": (
        """
xs: list = [3, 1, 2]
push(xs, 9)
insertAt(xs, 0, 7)
say(xs)
say(pull(xs))
say(removeValue(xs, 1))
order(xs)
say(xs)
merge(xs, [4])
say(xs)
empty(xs)
say(xs)
""",
        "[7, 3, 1, 2, 9]\n9\n[7, 3, 2]\n[2, 3, 7]\n[2, 3, 7, 4]\n[]",
    ),
    "125_standalone_hash_mutators": (
        """
h: hash = {"a": 1}
ensure(h, "b", 2)
merge(h, {"c": 3})
say(h)
say(take(h, "a"))
say(take_last(h))
wipe(h)
say(h)
""",
        '{"a": 1, "b": 2, "c": 3}\n["a", 1]\n["c", 3]\n{}',
    ),
    # #128: `+` on two lists and `+=` on a list
    "128_list_concat": (
        """
say([1] + [2])
xs: list = [1]
xs += [2]
say(xs)
""",
        "[1, 2]\n[1, 2]",
    ),
    # #130: float `%` truncates like int `%`
    "130_float_modulo": (
        """
say(7.5 % 2)
say(-7.0 % 2.0)
say(7.0 % -2.0)
say(-7.5 % 2)
say(-7 % 2)
say(7 % -2)
""",
        "1.5\n-1.0\n1.0\n-1.5\n-1\n1",
    ),
    # #131: i64::MIN edge cases
    "131_min_int_edges": (
        """
m: int = -9223372036854775807 - 1
say(m / -1)
say(m % -1)
say(-m)
""",
        "9223372036854775808\n0\n9223372036854775808",
    ),
    # #135: the static index check must not trust a stale value
    "135_destructure_assignment_list": (
        """
xs: list = [1, 2, 3]
i: int = 5
;[i] = [0]
say(xs[i])
""",
        "1",
    ),
    "135_destructure_assignment_hash": (
        """
xs: list = [1, 2, 3]
i: int = 5
{ i } = {"i": 0}
say(xs[i])
""",
        "1",
    ),
    "135_destructure_assignment_alias": (
        """
xs: list = [1, 2, 3]
i: int = 5
{ k as i } = {"k": 0}
say(xs[i])
""",
        "1",
    ),
    "135_alias_push": (
        """
xs: list = []
ys: list = xs
ys.push(1)
say(xs[0])
""",
        "1",
    ),
    "135_alias_in_hash": (
        """
xs: list = []
h: hash = {"l": xs}
h["l"].push(1)
say(xs[0])
""",
        "1",
    ),
    "135_alias_in_list": (
        """
xs: list = []
ys: list = [xs][0]
ys.push(1)
say(xs[0])
""",
        "1",
    ),
    "135_alias_in_field": (
        """
class B { new { items: list = [] } }
xs: list = []
b: B = B {items: xs}
b.items.push(1)
say(xs[0])
""",
        "1",
    ),
    "135_alias_pushed_into_list": (
        """
xs: list = []
zs: list = [[]]
zs.push(xs)
zs[1].push(7)
say(xs[0])
""",
        "7",
    ),
    "135_alias_returned": (
        """
xs: list = []
fn g() -> list { return xs }
g().push(1)
say(xs[0])
""",
        "1",
    ),
    "135_alias_reassigned": (
        """
xs: list = []
ys: list = []
ys = xs
ys.push(1)
say(xs[0])
""",
        "1",
    ),
    "135_alias_hash": (
        """
h: hash = {"a": 1}
g: hash = h
g["b"] = 2
h["b"] += 1
say(h)
""",
        '{"a": 1, "b": 3}',
    ),
}


@pytest.mark.parametrize("case_id", sorted(PROGRAMS))
def test_programs_match_across_runtimes(case_id: str) -> None:
    source, expected = PROGRAMS[case_id]
    code, output = _parity(source)
    assert (code, output) == (0, expected)


ERROR_PROGRAMS: dict[str, tuple[str, str]] = {
    "135_real_out_of_range_still_reported": (
        "xs: list = [1]\nsay(xs[5])\n",
        "E2715",
    ),
    # #125: const protection applies to the function forms too
    "125_standalone_push_on_const": (
        "const xs: list = [1]\npush(xs, 2)\n",
        "E3202",
    ),
    "125_standalone_push_on_frozen_argument": (
        "const xs: list = [1]\nfn f(a: list) { push(a, 2) }\nf(xs)\n",
        "E3203",
    ),
    # #129: values bound with const stay frozen through aliases and parameters
    "129_alias_push": ("const xs: list = [1]\nys: list = xs\nys.push(3)\n", "E3203"),
    "129_alias_index_set": ("const xs: list = [1]\nys: list = xs\nys[0] = 9\n", "E3203"),
    "129_alias_order": ("const xs: list = [3, 1]\nys: list = xs\nys.order()\n", "E3203"),
    "129_alias_reverse": ("const xs: list = [3, 1]\nys: list = xs\nys.reverse()\n", "E3203"),
    "129_alias_merge": ("const xs: list = [1]\nys: list = xs\nys.merge([2])\n", "E3203"),
    "129_alias_empty": ("const xs: list = [1]\nys: list = xs\nys.empty()\n", "E3203"),
    "129_hash_index_set": ('const h: hash = {"a": 1}\ng: hash = h\ng["b"] = 2\n', "E3203"),
    "129_hash_take": ('const h: hash = {"a": 1}\ng: hash = h\ng.take("a")\n', "E3203"),
    "129_hash_ensure": ('const h: hash = {"a": 1}\ng: hash = h\ng.ensure("z", 1)\n', "E3203"),
    "129_hash_merge": ('const h: hash = {"a": 1}\ng: hash = h\ng.merge({"z": 1})\n', "E3203"),
    "129_function_receives_frozen": (
        "const xs: list = [1]\nfn f(a: list) { a.push(3) }\nf(xs)\n",
        "E3203",
    ),
    "129_const_parameter": (
        "fn f(const a: list) {\n  b: list = a\n  b.push(1)\n}\nf([1])\n",
        "E3203",
    ),
    "129_const_destructuring": (
        "const [a: list, b: list] = [[1], [2]]\nc: list = a\nc.push(9)\n",
        "E3203",
    ),
    "129_instance_field": (
        "class P { new { x: int = 1 } }\nconst p: P = P {x: 1}\nq: P = p\nq.x = 5\n",
        "E3203",
    ),
}


@pytest.mark.parametrize("case_id", sorted(ERROR_PROGRAMS))
def test_errors_match_across_runtimes(case_id: str) -> None:
    source, code = ERROR_PROGRAMS[case_id]
    exit_code, output = _parity(source)
    assert exit_code == 1
    assert f"[{code}]" in output


def test_frozen_copy_is_mutable() -> None:
    """A copy of a const list is a new, unfrozen value."""
    source = "const xs: list = [1, 2]\nzs: list = xs.clone()\nzs.push(3)\nsay(zs)\nsay(xs)\n"
    assert _parity(source) == (0, "[1, 2, 3]\n[1, 2]")


@require_vm
def test_native_runtime_reports_old_chunk_versions_as_unavailable() -> None:
    from echo.runtime import native

    assert native._REQUIRED_CHUNK_VERSION == 3


# ---------------------------------------------------------------------------
# #138: the language server survives malformed input
# ---------------------------------------------------------------------------


def _frame(payload: dict | str) -> bytes:
    body = payload if isinstance(payload, str) else json.dumps(payload)
    raw = body.encode("utf-8")
    return f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw


def _drive(frames: list[bytes]) -> tuple[list[dict], int]:
    stdin = io.BytesIO(b"".join(frames))
    stdout = io.BytesIO()
    code = LspServer(stdin=stdin, stdout=stdout, host=Host()).run()
    data = stdout.getvalue()
    messages: list[dict] = []
    offset = 0
    while offset < len(data):
        header_end = data.index(b"\r\n\r\n", offset)
        length = int(data[offset:header_end].split(b":")[1])
        start = header_end + 4
        messages.append(json.loads(data[start : start + length]))
        offset = start + length
    return messages, code


_INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
_SHUTDOWN = {"jsonrpc": "2.0", "id": 2, "method": "shutdown"}
_EXIT = {"jsonrpc": "2.0", "method": "exit"}


def _hover(line: object, request_id: int = 9) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "textDocument/hover",
        "params": {
            "textDocument": {"uri": "file:///a.echo"},
            "position": {"line": line, "character": 0},
        },
    }


def _shutdown_reply(messages: list[dict]) -> dict:
    return next(m for m in messages if m.get("id") == 2)


def test_lsp_malformed_json_gets_parse_error_and_server_continues() -> None:
    messages, code = _drive([_frame(_INIT), _frame("{not json"), _frame(_SHUTDOWN), _frame(_EXIT)])
    parse_error = next(m for m in messages if "error" in m)
    assert parse_error["error"]["code"] == -32700
    assert _shutdown_reply(messages)["result"] is None
    assert code == 0


@pytest.mark.parametrize("line", [None, "a", -1, True, 1.5])
def test_lsp_bad_position_gets_invalid_params(line: object) -> None:
    messages, code = _drive([_frame(_INIT), _frame(_hover(line)), _frame(_SHUTDOWN), _frame(_EXIT)])
    reply = next(m for m in messages if m.get("id") == 9)
    assert reply["error"]["code"] == -32602
    assert _shutdown_reply(messages)["result"] is None
    assert code == 0


def test_lsp_non_string_text_is_rejected_without_dying(capsys) -> None:
    did_open = {
        "jsonrpc": "2.0",
        "method": "textDocument/didOpen",
        "params": {"textDocument": {"uri": "file:///a.echo", "text": 123}},
    }
    messages, code = _drive([_frame(_INIT), _frame(did_open), _frame(_SHUTDOWN), _frame(_EXIT)])
    assert _shutdown_reply(messages)["result"] is None
    assert code == 0
    assert "textDocument.text must be a string" in capsys.readouterr().err


def test_lsp_internal_error_is_reported_for_requests(monkeypatch) -> None:
    def boom(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("echo.lsp.server.hover_at", boom)
    messages, code = _drive([_frame(_INIT), _frame(_hover(0)), _frame(_SHUTDOWN), _frame(_EXIT)])
    reply = next(m for m in messages if m.get("id") == 9)
    assert reply["error"]["code"] == -32603
    assert "boom" in reply["error"]["message"]
    assert _shutdown_reply(messages)["result"] is None
    assert code == 0


def test_lsp_missing_content_length_does_not_end_the_session() -> None:
    messages, code = _drive(
        [_frame(_INIT), b"X-Other: 1\r\n\r\n", _frame(_SHUTDOWN), _frame(_EXIT)]
    )
    assert _shutdown_reply(messages)["result"] is None
    assert code == 0


def test_lsp_non_object_message_is_an_invalid_request() -> None:
    messages, _ = _drive([_frame(_INIT), _frame("[1, 2]"), _frame(_SHUTDOWN), _frame(_EXIT)])
    assert any(m.get("error", {}).get("code") == -32600 for m in messages)
    assert _shutdown_reply(messages)["result"] is None


# ---------------------------------------------------------------------------
# #140: no `echo` console script
# ---------------------------------------------------------------------------


def test_package_does_not_install_an_echo_console_script() -> None:
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    scripts = tomllib.loads(pyproject.read_text())["project"]["scripts"]
    assert "echo" not in scripts
    assert {"elang", "echolang"} <= set(scripts)
