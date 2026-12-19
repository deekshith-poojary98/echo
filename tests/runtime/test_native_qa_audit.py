"""Regression tests for the Echo 3.1.0 QA audit (issues #96–#118).

Each native case runs the same program with ``--runtime python`` and
``--runtime native`` (strict: no fallback) and requires the same exit code,
stdout and diagnostic (code, message, line and column).
"""

from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO

import pytest

from echo.cli.main import run_source
from echo.runtime.host import Host
from helpers import run_echo


def _has_vm() -> bool:
    try:
        import echo_vm  # noqa: F401

        return True
    except ImportError:
        return False


require_vm = pytest.mark.skipif(not _has_vm(), reason="echo_vm extension not built")


def _run(source: str, runtime: str) -> tuple[int, str]:
    out = StringIO()
    with redirect_stdout(out):
        code = run_source(
            source, filename="<qa>", plain=True, host=Host(require_std=True), runtime=runtime
        )
    # The walker also prints its call stack; the native VM does not keep one.
    return code, out.getvalue().split("Stack:")[0].rstrip()


def _assert_parity(source: str) -> tuple[int, str]:
    python = _run(source, "python")
    native = _run(source, "native")
    assert native == python, f"python:\n{python[1]}\n\nnative:\n{native[1]}"
    return python


PARITY_CASES: dict[str, tuple[str, str]] = {
    "96_globals_in_functions": (
        """
count: int = 0
names: list = []
fn bump(n: int) {
    use mut count;
    use mut names;
    count += n
    names.push("x")
    names[0] = "y"
}
bump(2)
bump(3)
say(count, names)
fn shadow() {
    count: int = 100
    say(count)
}
shadow()
say(count)
""",
        "5 [\"y\", \"x\"]\n100\n5",
    ),
    "97_named_arguments": (
        """
fn describe(name: str, age: int) -> str { return "${name} is ${age}" }
say(describe(age: 21, name: "Alice"))
fn greet(name: str, greeting: str = "Hello", punct: str = "!") -> str {
    return "${greeting}, ${name}${punct}"
}
say(greet("Bob", punct: "?"))
say(slice([1, 2, 3, 4], end: 3, start: 1))
""",
        "Alice is 21\nHello, Bob?\n[2, 3]",
    ),
    "98_default_parameters": (
        """
fn greet(name: str, greeting: str = "Hello") -> str { return "${greeting}, ${name}" }
say(greet("Ann"))
say(greet("Ann", "Hi"))
fn scaled(x: int, factor: int = x * 2) -> int { return x * factor }
say(scaled(3))
""",
        "Hello, Ann\nHi, Ann\n18",
    ),
    "99_destructured_parameters": (
        """
fn sum([a: int, b: int]) -> int { return a + b }
fn who({ name: str }) -> str { return name }
say(sum([1, 2]), who({"name": "Zed"}));
[x: int, y: int, rest: int...] = [1, 2, 3, 4]
{ name: str, age as years: int } = {"name": "q", "age": 3};
say(x, y, rest, name, years)
class P { new { px: int; py: int; } }
{ px: int, py: int } = P { px: 5, py: 6 }
say(px + py)
""",
        "3 Zed\n1 2 [3, 4] q 3\n11",
    ),
    "100_variadic_parameters": (
        """
fn total(base: int, parts: int...) -> int {
    t: int = base
    foreach p: int in parts { t += p }
    return t
}
say(total(1), total(1, 2, 3))
""",
        "1 6",
    ),
    "102_echo_functions_as_callbacks": (
        """
fn double(x: int) -> int { return x * 2 }
fn add(a: int, b: int) -> int { return a + b }
fn even(x: int) -> bool { return x % 2 == 0 }
nums: list = [1, 2, 3, 4]
say(nums.map(double), nums.reduce(0, add), nums.filter(even))
say(nums.some(even), nums.every(even), nums.findIndex(even))
""",
        "[2, 4, 6, 8] 10 [2, 4]\ntrue false 1",
    ),
    "105_arbitrary_precision_int": (
        """
say(9223372036854775807 + 1)
say(100000000000000000000 * 3)
say(type(9223372036854775807 + 1))
say(-9223372036854775807 - 2)
""",
        "9223372036854775808\n300000000000000000000\nint\n-9223372036854775809",
    ),
    "107_positional_construction": (
        """
class P {
    new { x: int; y: int = 0; }
}
p: P = P(3, 4)
say(p.x + p.y, P(5))
""",
        "7 P {x: 5, y: 0}",
    ),
    "108_type_of_function": (
        """
fn f() {}
say(type(say), type(f), f)
""",
        "fn fn <fn f>",
    ),
    "112_field_order_with_defaults": (
        """
class P {
    new { x: int = 1; y: int = 0; }
}
say(P { y: 2 })
""",
        "P {x: 1, y: 2}",
    ),
    "111_trace_column_and_function": (
        """
v: int = trace(3)
fn t(x: int) { trace(x) }
t(4)
""",
        "TRACE: 3 (in global) at <qa>:2:10\nTRACE: 4 (in t) at <qa>:3:16",
    ),
}


ERROR_CASES: dict[str, tuple[str, str]] = {
    "103_missing_hash_key": (
        'h: hash = {"a": 1}\nsay(h["b"])\nsay("after")\n',
        "Error[E2711]: Key 'b' not found in hash",
    ),
    "104_declared_type_enforced": (
        'd: dynamic = "s"\nn: int = d\nsay(n)\n',
        "Error[E2001]: Cannot assign str to int variable 'n'",
    ),
    "104_parameter_type_at_call_site": (
        'fn f(x: int) { say(x) }\ny: dynamic = "s"\n    f(y)\n',
        "Error[E2706]: Argument 'x' in function 'f' must be of type int, got str",
    ),
    "104_field_type": (
        'class P { new { x: int; } }\nv: dynamic = "no"\np = P { x: v }\n',
        "Error[E2001]: Cannot assign str to int variable 'x'",
    ),
    "104_typed_function_mixed_call_sites": (
        'fn sq(n: int) -> int { return n * n }\nsay(sq(3), map([1, 2], sq))\nd: dynamic = "x"\nsay(sq(d))\n',
        "Error[E2706]: Argument 'n' in function 'sq' must be of type int, got str\n  --> <qa>:4:5",
    ),
    "104_callback_argument_type": (
        'fn dbl(x: int) -> int { return x * 2 }\nd: dynamic = ["a"]\nsay(map(d, dbl))\n',
        "Error[E2706]",
    ),
    "109_fail_keeps_code": ('say("pre")\nfail("boom")\n', "Error[E2825]: boom"),
    "109_assert_keeps_code": ('z: int = 2\nassert(z == 1, "z must be 1")\n', "Error[E2819]"),
    "109_asint_keeps_code": ('say(asInt("abc"))\n', "Error[E2606]"),
    "110_list_index_label_and_column": (
        'xs: list = [1]\ni: int = asInt("5")\nsay(xs[i])\n',
        "Index Error: Error[E2715]: List index 5 out of range",
    ),
    "110_deep_recursion_location": (
        "fn deep(n: int) -> int { return deep(n + 1) }\ndeep(0)\n",
        "Error[E2797]: Call stack nested too deeply\n  --> <qa>:1:33",
    ),
    "118_float_division_by_zero": (
        'z: float = asFloat("0")\nsay(1.5 / z)\nsay("after")\n',
        "Error[E2102]: division by zero",
    ),
    "list_destructuring_length": ("[c: int, d: int] = [1]\n", "Error[E3205]"),
    "list_destructuring_element_type": (
        'v: dynamic = ["s"];\n[c: int] = v\n',
        "Error[E2001]: Cannot assign str to int variable 'c'",
    ),
    "destructured_parameter_shape": (
        "fn pair([a: int, b: int]) -> int { return a + b }\nsay(pair([1, 2, 3]))\n",
        "Error[E3205]",
    ),
    "too_many_arguments": (
        "fn f(x: int, y: int) -> int { return x + y }\nsay(f(1, 2, 3))\n",
        "Error[E2202]",
    ),
    "for_by_zero": (
        "step: int = asInt(\"0\")\nfor i: int in 0..3 by step { say(i) }\n",
        "Error[E2702]",
    ),
}


@require_vm
@pytest.mark.native
@pytest.mark.parametrize("case_id", sorted(PARITY_CASES))
def test_native_matches_python(case_id: str) -> None:
    source, expected = PARITY_CASES[case_id]
    code, output = _assert_parity(source)
    assert code == 0
    assert output == expected


@require_vm
@pytest.mark.native
@pytest.mark.parametrize("case_id", sorted(ERROR_CASES))
def test_native_errors_match_python(case_id: str) -> None:
    source, expected = ERROR_CASES[case_id]
    code, output = _assert_parity(source)
    assert code == 1
    assert expected in output
    assert "after" not in output


@require_vm
@pytest.mark.native
def test_bound_method_value_falls_back_under_auto() -> None:
    """#106: `p.length` is a bound method, not the builtin len()."""
    source = """
class P {
    new { x: int; }
    fn length(this) -> int { return this.x }
}
p: P = P { x: 5 }
bound: fn() -> int = p.length
say(bound())
xs = [1, 2, 3]
say(xs.length, xs.length(), P.length(p))
"""
    assert _run(source, "auto") == (0, "5\n<fn length> 3 5")
    code, output = _run(source, "native")
    assert code == 1
    assert "E3901" in output


@require_vm
@pytest.mark.native
def test_unbound_method_value_runs_natively() -> None:
    source = """
class P {
    new { x: int; }
    fn length(this) -> int { return this.x }
}
f: fn(P) -> int = P.length
say(f(P { x: 7 }), [1, 2].length())
"""
    assert _assert_parity(source) == (0, "7 2")


@require_vm
@pytest.mark.native
def test_old_echo_vm_is_reported_as_unavailable(monkeypatch) -> None:
    import echo_vm

    from echo.runtime.native import NativeRuntimeUnavailable, run_native_source

    monkeypatch.setattr(echo_vm, "CHUNK_VERSIONS", (1,), raising=False)
    with pytest.raises(NativeRuntimeUnavailable):
        run_native_source("say(1)\n", host=Host(require_std=True), capture=True)
    assert _run("say(1)\n", "auto") == (0, "1")


def test_static_string_index_uses_string_code() -> None:
    """#115: a constant out-of-range string index is E2713, not the list code."""
    result = run_echo('s: str = "ab"\nsay(s[5])\n')
    assert result.exit_code == 1
    assert "E2713" in result.output
    assert "E2715" not in result.output


def test_default_method_on_null_receiver() -> None:
    """#117: the documented method form works when the receiver is null."""
    result = run_echo('x: dynamic = null\nsay(x.default("guest"))\nsay(x.default(fallback: "kw"))\n')
    assert result.exit_code == 0
    assert result.lines == ["guest", "kw"]


def test_error_panel_does_not_eat_brackets(monkeypatch, capsys) -> None:
    """Rich panels must print source snippets like `xs[i]` verbatim."""
    import importlib

    cli = importlib.import_module("echo.cli.main")

    if cli.Console is None:
        pytest.skip("rich not installed")
    cli._print_plain_error("Index Error", "say(xs[i]) [bold]x[/bold]", plain=False)
    printed = capsys.readouterr().out
    assert "xs[i]" in printed
    assert "[bold]x[/bold]" in printed
