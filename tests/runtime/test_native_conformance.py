"""Native VM ↔ Python tree-walker conformance for the supported subset.

Requires the `echo_vm` extension (`maturin develop … --features python --release`).
Run: pytest tests/runtime/test_native_conformance.py -q
"""

from __future__ import annotations

import pytest

from echo.frontend.lexer import Lexer
from echo.frontend.parser import Parser
from echo.runtime.compiler import NativeCompileError, compile_program
from echo.runtime.host import Host
from echo.semantics.analyzer import SemanticAnalyzer
from helpers import assert_runtime_parity, run_echo

pytestmark = pytest.mark.native


def _has_vm() -> bool:
    try:
        import echo_vm  # noqa: F401

        return True
    except ImportError:
        return False


require_vm = pytest.mark.skipif(not _has_vm(), reason="echo_vm extension not built")


# --- parity cases: (id, source) -------------------------------------------------

PARITY_CASES: list[tuple[str, str]] = [
    (
        "arith_basic",
        """
say(1 + 2 * 3);
say(10 / 3);
say(10 % 3);
say(-5 + 2);
""",
    ),
    (
        "compare_and_bool",
        """
say(1 < 2);
say(2 <= 2);
say(3 > 2);
say(3 >= 4);
say(1 == 1);
say(1 != 2);
say(true && false);
say(false || true);
say(!false);
""",
    ),
    (
        "locals_assign",
        """
x = 10;
x += 5;
x -= 2;
x *= 2;
say(x);
""",
    ),
    (
        "if_else",
        """
n = 3;
if n > 2 {
  say("big");
} else {
  say("small");
}
if n < 0 {
  say("neg");
} else {
  say("nonneg");
}
""",
    ),
    (
        "if_expression",
        """
n = 4;
msg = if n % 2 == 0 { "even" } else { "odd" };
say(msg);
""",
    ),
    (
        "while_countdown",
        """
n = 3;
while n > 0 {
  say(n);
  n -= 1;
}
say("done");
""",
    ),
    (
        "for_exclusive",
        """
total = 0;
for i: int in 0...5 {
  total += i;
}
say(total);
""",
    ),
    (
        "for_inclusive",
        """
total = 0;
for i: int in 0..4 {
  total += i;
}
say(total);
""",
    ),
    (
        "for_by_step",
        """
for i: int in 0...10 by 3 {
  say(i);
}
""",
    ),
    (
        "for_negative_step_inclusive",
        """
for i: int in 3..0 by -1 {
  say(i);
}
""",
    ),
    (
        "for_negative_step_exclusive",
        """
for i: int in 5...0 by -2 {
  say(i);
}
""",
    ),
    (
        "for_negative_step_empty",
        """
for i: int in 0..3 by -1 {
  say(i);
}
say("done");
""",
    ),
    (
        "for_negative_step_continue",
        """
for i: int in 3..0 by -1 {
  if i == 2 { continue; }
  say(i);
}
""",
    ),
    (
        "for_countdown_fn",
        """
fn countdown(start: int) {
  for i: int in start..0 by -1 {
    say(i);
  }
}
countdown(3);
""",
    ),
    (
        "fn_call_return",
        """
fn add(a: int, b: int) -> int {
  return a + b;
}
say(add(20, 22));
""",
    ),
    (
        "fn_nested_calls",
        """
fn twice(x: int) -> int { return x + x; }
fn pipe(x: int) -> int { return twice(twice(x)); }
say(pipe(3));
""",
    ),
    (
        "fib_10",
        """
fn fib(n: int) -> int {
  if n <= 1 { return n; }
  return fib(n - 1) + fib(n - 2);
}
say(fib(10));
""",
    ),
    (
        "list_index_get",
        """
xs = [10, 20, 30];
say(xs[0]);
say(xs[2]);
say(xs.length());
""",
    ),
    (
        "list_index_set",
        """
xs = [1, 2, 3];
xs[1] = 99;
say(xs[0]);
say(xs[1]);
say(xs[2]);
""",
    ),
    (
        "foreach_sum",
        """
total = 0;
foreach x: int in [1, 2, 3, 4, 5] {
  total += x;
}
say(total);
""",
    ),
    (
        "hash_lookup",
        """
h = { a: 7, b: 8 };
say(h["a"]);
say(h["b"]);
""",
    ),
    (
        "hash_escaped_key",
        """
quoted: hash = { "he said \\"hi\\"": 1 };
say(quoted.has("he said \\"hi\\""));
say(quoted["he said \\"hi\\""]);
tabbed: hash = { "a\\tb": 2 };
say(tabbed.has("a\\tb"));
say(tabbed["a\\tb"]);
""",
    ),
    (
        "and_or_are_bool",
        """
say(1 && 2);
say("" || "fallback");
x: bool = 1 && 2;
say(x);
say(0 && 1);
say("hi" || 0);
""",
    ),
    (
        "nested_for_same_line",
        """
total: int = 0;
for i: int in 0...2 { for j: int in 0...100 { total += 1; } }
say(total);
""",
    ),
    (
        "nested_for_same_name",
        """
for i: int in 0...3 {
  for i: int in 0...2 {
    say(i);
  }
}
""",
    ),
    (
        "for_does_not_clobber_outer",
        """
x: int = 99;
for x: int in 0...3 {
  say(x);
}
say(x);
""",
    ),
    (
        "nested_foreach_same_line",
        """
foreach a: int in [1, 2] { foreach b: int in [10, 20] { say(a); say(b); } }
""",
    ),
    (
        "hash_stored_null",
        """
h = { "a": null };
say(h["a"]);
""",
    ),
    (
        "string_literal_and_concat_interp",
        """
name = "Echo";
n = 3;
say("hi");
say("hi ${name}");
say("n=${n}");
""",
    ),
    (
        "short_circuit",
        """
fn boom() -> bool {
  say("boom");
  return true;
}
say(false && boom());
say(true || boom());
""",
    ),
    (
        "multi_say_args",
        """
say(1, 2, 3);
say("a", "b");
""",
    ),
    (
        "float_arith",
        """
say(1.5 + 2.25);
say(3.0 * 2.0);
""",
    ),
    (
        "break_continue",
        """
n = 0;
while n < 10 {
  n += 1;
  if n == 3 { continue; }
  if n == 5 { break; }
  say(n);
}
""",
    ),
    (
        "hash_index_set",
        """
h = { "a": 1 };
h["a"] = 2;
h["b"] = 3;
say(h["a"]);
say(h["b"]);
""",
    ),
    (
        "index_compound",
        """
xs = [10, 20];
xs[0] += 5;
say(xs[0]);
""",
    ),
    (
        "builtins_core",
        """
say(asInt("42"));
say(asString(7));
xs = [1];
xs.push(2);
say(xs.length());
say(type(1));
""",
    ),
    (
        "list_length_compare",
        """
nums: list = [2, 7, 11, 15];
i: int = 0;
say(nums.length());
say(i < nums.length());
""",
    ),
    (
        "switch_literal_else",
        """
x: int = 1;
switch x {
  0 { say("zero"); }
  1 { say("one"); }
  else { say("other"); }
}
x = 9;
switch x {
  0 { say("zero"); }
  1 { say("one"); }
  else { say("other"); }
}
""",
    ),
    (
        "switch_soft_literal",
        """
x: int = 2;
switch x {
  0 { say("zero"); }
  1 { say("one"); }
  2 { say("two"); }
  else { say("other"); }
}
""",
    ),
    (
        "switch_bool_literals",
        """
flag: bool = false;
switch flag {
  true { say("yes"); }
  false { say("no"); }
}
""",
    ),
    (
        "switch_type_union",
        """
id: int | str = "x";
switch id {
  int n { say(n); }
  str s { say(s); }
}
id = 7;
switch id {
  int n { say(n); }
  str s { say(s); }
}
""",
    ),
    (
        "switch_string_unescape",
        r"""
x: str = "a\tb";
switch x {
  "a\tb" { say("tab"); }
  else { say("missed"); }
}
""",
    ),
    (
        "classes_point",
        """
class Point {
  new { x: int = 0; y: int = 0; }
  fn length(this) -> int { return this.x * this.x + this.y * this.y; }
  fn bump(this) -> void { this.x += 1; }
}
p: Point = Point { x: 3, y: 4 };
say(p.length());
p.bump();
say(p.x);
""",
    ),
    (
        "class_method_on_construction",
        """
class Point {
  new { x: int; y: int; }
  fn length(this) -> int { return this.x + this.y; }
}
say(Point { x: 3, y: 4 }.length());
""",
    ),
    (
        "class_method_on_dynamic",
        """
class Point {
  new { x: int; y: int; }
  fn length(this) -> int { return this.x + this.y; }
}
p: dynamic = Point { x: 3, y: 4 };
say(p.length());
""",
    ),
    (
        "class_method_on_list_element",
        """
class Point {
  new { x: int; y: int; }
  fn length(this) -> int { return this.x + this.y; }
}
items: list = [Point { x: 3, y: 4 }];
say(items[0].length());
""",
    ),
    (
        "dynamic_list_length_still_builtin",
        """
xs: dynamic = [1, 2, 3];
say(xs.length());
""",
    ),
    (
        "function_type_accepts_matching_dynamic",
        """
fn apply(cb: fn(int) -> int, x: int) -> int {
  return cb(x);
}
fn double(x: int) -> int {
  return x * 2;
}
g: dynamic = double;
say(apply(g, 21));
""",
    ),
    (
        "function_union_accepts_int_or_matching_fn",
        """
fn take(cb: int | fn(int) -> int) {
  say("ok");
}
fn double(x: int) -> int {
  return x * 2;
}
n: dynamic = 3;
take(n);
g: dynamic = double;
take(g);
""",
    ),
    (
        "classes_length_field",
        """
class Rect {
  new { width: int; length: int; }
}
r: Rect = Rect { width: 3, length: 4 };
say(r.length);
r = Rect { width: 1, length: 2 };
say(r.length);
""",
    ),
    (
        "structural_equality",
        """
class Point {
  new { x: int; y: int; }
}
xs = [1, 2];
ys = [1, 2];
say(xs == ys);
say(xs == xs);
say([1] == [2]);
say({"a": 1} == {"a": 1});
say({"a": 1} == {"a": 2});
say([true] == [1]);
nested = [[1, 2], [3]];
say(nested.contains([1, 2]));
a: Point = Point { x: 1, y: 2 };
b: Point = Point { x: 1, y: 2 };
c: Point = Point { x: 1, y: 3 };
say(a == b);
say(a == c);
""",
    ),
    (
        "cyclic_list_equality",
        """
left: list = [];
left.push(left);
right: list = [];
right.push(right);
say(left == left);
say(left == right);
mixed: list = [];
mixed.push(true);
mixed.push(mixed);
other: list = [];
other.push(1);
other.push(other);
say(mixed == other);
""",
    ),
    (
        "if_while_for_shadow",
        """
fn test() {
  x: int = 1;
  if true {
    x: int = 2;
    say(x);
  }
  say(x);
  n: int = 0;
  while n < 1 {
    x: int = 9;
    say(x);
    n += 1;
  }
  say(x);
  for i: int in 0...1 {
    x: int = 7;
    say(x);
  }
  say(x);
}
test();
""",
    ),
    (
        "switch_bind_does_not_clobber",
        """
fn test() {
  s: str = "outer";
  id: int | str = "x";
  switch id {
    int n { say("int"); }
    str s { say(s); }
  }
  say(s);
}
test();
""",
    ),
    (
        "nan_compare_unordered",
        """
x: float = 1e308;
infv: float = x * 10.0;
nanv: float = infv % 1.0;
n: int = 0;
while nanv <= 0.0 {
  n += 1;
  if n > 3 { break; }
}
say(n);
say(nanv == nanv);
say(nanv <= 0.0);
""",
    ),
    (
        "clone_cyclic_list",
        """
xs: list = [];
xs.push(xs);
cloned: list = xs.clone();
say(cloned == xs);
say(cloned);
""",
    ),
    (
        "union_class_param_keeps_value",
        """
class A { new { x: int; } }
class B { new { y: int; } }
fn take(v: A | B) {
  say("accepted");
  say(v);
}
take(A { x: 1 });
take(B { y: 2 });
""",
    ),
    (
        "object_type_param_accepts_shape",
        """
fn f(h: { x: int }) {
  say("ok");
  say(h["x"]);
}
f({ "x": 7 });
""",
    ),
]

@require_vm
@pytest.mark.parametrize("case_id,source", PARITY_CASES, ids=[c[0] for c in PARITY_CASES])
def test_parity_with_python_runtime(case_id: str, source: str):
    assert_runtime_parity(source, filename=f"<parity:{case_id}>")


@require_vm
def test_native_rejects_interface():
    host = Host(require_std=True)
    source = """
interface Shape {
  fn area(this) -> int;
}
"""
    tokens = Lexer().tokenize(source, filename="<t>")
    program = Parser(tokens).parse()
    SemanticAnalyzer().analyze(
        program, scope=SemanticAnalyzer.prelude_scope(program.location, host)
    )
    with pytest.raises(NativeCompileError) as exc:
        compile_program(program)
    assert "interface" in str(exc.value).lower()


@require_vm
def test_native_rejects_switch_destructure():
    host = Host(require_std=True)
    source = """
pair: list = [1, 2];
switch pair {
  [a: int, b: int] { say(a); }
  else { say("no"); }
}
"""
    tokens = Lexer().tokenize(source, filename="<t>")
    program = Parser(tokens).parse()
    SemanticAnalyzer().analyze(
        program, scope=SemanticAnalyzer.prelude_scope(program.location, host)
    )
    with pytest.raises(NativeCompileError) as exc:
        compile_program(program)
    assert "destructuring" in str(exc.value).lower()


@require_vm
def test_native_div_by_zero_aborts():
    result = run_echo("say(1 / 0);\n", host=Host(require_std=True), runtime="native")
    assert result.exit_code != 0
    assert "division" in result.output.lower() or "Error" in result.output or result.exit_code == 1


def test_native_runtime_error_maps_missing_hash_key():
    from echo.runtime.native import _native_runtime_error

    error = _native_runtime_error(
        "Key 'b' not found in hash",
        "<t>",
        'h = { "a": 1 };\nsay(h["b"]);\n',
        2,
        5,
        "E2711",
    )
    assert error.code == "E2711"
    assert error.message == "Key 'b' not found in hash"
    assert (error.location.line, error.location.column) == (2, 5)


def test_native_runtime_error_maps_codes_to_error_classes():
    from echo.errors import ArgumentError, EchoIndexError, EchoNameError, EchoTypeError
    from echo.runtime.native import _native_runtime_error

    cases = {
        "E2715": EchoIndexError,
        "E2706": EchoTypeError,
        "E2202": ArgumentError,
        "E2002": EchoNameError,
    }
    for code, error_class in cases.items():
        assert type(_native_runtime_error("boom", "<t>", "", 1, 1, code)) is error_class
    plain = _native_runtime_error("for-loop step 'by 0' is not allowed", "<t>", "", 1, 1, "E2702")
    assert type(plain).__name__ == "EchoRuntimeError"


@require_vm
def test_native_foreach_rejects_wrong_element_type():
    from echo.errors import EchoTypeError
    from echo.runtime.native import run_native_source

    with pytest.raises(EchoTypeError) as exc:
        run_native_source(
            """
items: list = [];
items.push(1);
items.push("x");
foreach v: int in items {
  say(v);
}
""",
            host=Host(require_std=True),
        )
    assert exc.value.code == "E2703"
    assert "Loop variable v" in exc.value.message


@require_vm
def test_native_for_by_zero_is_e2702():
    from echo.errors import EchoRuntimeError
    from echo.runtime.native import run_native_source

    with pytest.raises(EchoRuntimeError) as exc:
        run_native_source(
            "for i: int in 0..3 by 0 { say(i); }\n",
            host=Host(require_std=True),
        )
    assert exc.value.code == "E2702"
    assert "by 0" in exc.value.message


@require_vm
def test_native_return_rejects_wrong_dynamic_type():
    from echo.errors import EchoTypeError
    from echo.runtime.native import run_native_source

    with pytest.raises(EchoTypeError) as exc:
        run_native_source(
            """
fn f() -> int {
  x: dynamic = "hi";
  return x;
}
say(f());
""",
            host=Host(require_std=True),
        )
    assert exc.value.code == "E2207"
    assert "must return type int" in exc.value.message


@require_vm
def test_native_union_of_classes_rejects_wrong_dynamic():
    from echo.errors import EchoTypeError
    from echo.runtime.native import run_native_source

    with pytest.raises(EchoTypeError) as exc:
        run_native_source(
            """
class A { new { x: int; } }
class B { new { y: int; } }
fn take(v: A | B) {
  say("accepted");
}
val: dynamic = "nope";
take(val);
""",
            host=Host(require_std=True),
        )
    assert exc.value.code == "E2706"
    assert "A | B" in exc.value.message


@require_vm
def test_native_member_compound_rejects_field_type():
    from echo.errors import EchoTypeError
    from echo.runtime.native import run_native_source

    with pytest.raises(EchoTypeError) as exc:
        run_native_source(
            """
class Point { new { x: int = 0; } }
p: Point = Point {};
p.x += 0.5;
""",
            host=Host(require_std=True),
        )
    assert exc.value.code == "E2001"
    assert "int variable 'x'" in exc.value.message


@require_vm
def test_native_empty_rejects_hash():
    from echo.errors import EchoTypeError
    from echo.runtime.native import run_native_source

    with pytest.raises(EchoTypeError) as exc:
        run_native_source(
            """
fn wipe_it(x: dynamic) {
  x.empty();
}
h: hash = { a: 1 };
wipe_it(h);
""",
            host=Host(require_std=True),
        )
    assert exc.value.code == "E2401"
    assert "empty() can only be called on lists" in exc.value.message


@require_vm
def test_native_object_type_rejects_wrong_hash():
    from echo.errors import EchoRuntimeError, EchoTypeError
    from echo.runtime.native import run_native_source

    with pytest.raises((EchoTypeError, EchoRuntimeError)) as exc:
        run_native_source(
            """
fn f(h: { x: int }) {
  say("ok");
}
val: dynamic = { "y": 1 };
f(val);
""",
            host=Host(require_std=True),
        )
    assert exc.value.code in {"E2706", "E2711"}


@require_vm
def test_native_missing_hash_key_is_e2711():
    from echo.errors import EchoRuntimeError
    from echo.runtime.native import run_native_source

    with pytest.raises(EchoRuntimeError) as exc:
        run_native_source(
            'h = { "a": 1 };\nsay(h["b"]);\n',
            host=Host(require_std=True),
        )
    assert exc.value.code == "E2711"
    assert "Key 'b' not found in hash" in exc.value.message


@require_vm
def test_cli_runtime_native_flag(tmp_path):
    from echo.cli.main import main

    path = tmp_path / "hi.echo"
    path.write_text("say(1 + 1);\n", encoding="utf-8")
    code = main([str(path), "--plain", "--runtime", "native"])
    assert code == 0


@require_vm
def test_auto_mkdir_then_fail_does_not_rerun_python(tmp_path):
    from io import StringIO
    from contextlib import redirect_stdout

    from echo.cli.main import run_file
    from echo.runtime.host import Host

    target = tmp_path / "once"
    path = tmp_path / "app.echo"
    path.write_text(
        f'mkdir("{target.as_posix()}");\nfail("boom");\n',
        encoding="utf-8",
    )
    buf = StringIO()
    with redirect_stdout(buf):
        code = run_file(str(path), plain=True, host=Host(require_std=False), runtime="auto")
    output = buf.getvalue()
    assert code == 1
    assert target.is_dir()
    assert "already exists" not in output.lower()
    assert "boom" in output.lower()


@require_vm
def test_native_exit_returns_status_without_python_rerun():
    result = run_echo("say(\"bye\");\nexit(2);\n", host=Host(require_std=True), runtime="native")
    assert result.exit_code == 2
    assert "bye" in result.output


@require_vm
def test_native_function_type_rejects_wrong_signature_through_dynamic():
    from echo.errors import EchoTypeError
    from echo.runtime.native import run_native_source

    with pytest.raises(EchoTypeError) as exc:
        run_native_source(
            """
fn apply(cb: fn(int) -> int, x: int) -> int {
  return cb(x);
}
fn stringify(x: dynamic) -> int {
  return length(asString(x));
}
g: dynamic = stringify;
say(apply(g, 99));
""",
            host=Host(require_std=True),
        )
    assert exc.value.code == "E2706"
    assert "fn(int)" in exc.value.message


@require_vm
def test_native_function_union_rejects_wrong_signature_through_dynamic():
    from echo.errors import EchoTypeError
    from echo.runtime.native import run_native_source

    with pytest.raises(EchoTypeError) as exc:
        run_native_source(
            """
fn take(cb: int | fn(int) -> int) {
  say("accepted");
}
fn stringify(x: dynamic) -> int {
  return length(asString(x));
}
g: dynamic = stringify;
take(g);
""",
            host=Host(require_std=True),
        )
    assert exc.value.code == "E2706"


@require_vm
def test_native_index_assign_rejects_wrong_field_type():
    from echo.errors import EchoTypeError
    from echo.runtime.native import run_native_source

    with pytest.raises(EchoTypeError) as exc:
        run_native_source(
            """
p: { name: str, age: int } = { name: "Ada", age: 36 };
p["age"] = "old";
say(p["age"]);
""",
            host=Host(require_std=True),
        )
    assert exc.value.code == "E2001"


@require_vm
def test_native_index_assign_rejects_exact_extra_field():
    from echo.errors import EchoTypeError
    from echo.runtime.native import run_native_source

    with pytest.raises(EchoTypeError) as exc:
        run_native_source(
            """
b: exact { x: int } = { x: 1 };
b["y"] = 2;
say(b);
""",
            host=Host(require_std=True),
        )
    assert exc.value.code == "E3208"


@require_vm
def test_native_ensure_rejects_exact_extra_field():
    from echo.errors import EchoTypeError
    from echo.runtime.native import run_native_source

    with pytest.raises(EchoTypeError) as exc:
        run_native_source(
            """
b: exact { x: int } = { x: 1 };
b.ensure("y", 2);
say(b);
""",
            host=Host(require_std=True),
        )
    assert exc.value.code == "E3208"
