# Language index

Navigable index of Echo’s language surface. **Normative detail** lives in the contracts linked below. This page is a map, not a second semantics document.

| Contract | Role |
| --- | --- |
| [Language semantics](/language-semantics) | Values, types, statements, functions, classes, execution |
| [Module semantics](/module-semantics) | `export` / `import`, paths, `std/…` |
| [Failure model](/failure-model) | Abort default, inquiry, `*Or` twins |

Library callables: [Library index](/library/index).

---

## Values

Echo values are `int`, `float`, `str`, `bool`, `null`, `list`, `hash`, and functions (user `fn` / lambda, or standalone / bound builtins).

- `bool` is **not** a subtype of `int` (`true == 1` is `false`).
- `null` is a value; it is not “name does not exist.”
- `int` is arbitrary-precision; `float` is IEEE-754 binary64.

Deep rules: [Language semantics — Values](/language-semantics#values).

---

## Types

Variables are introduced with a type; reassignment does not repeat it:

```echo
name: str = "Echo";
name = "Echo 2";
```

| Form | Meaning |
| --- | --- |
| `int` `float` `str` `bool` `dynamic` `list` `hash` | Built-in types |
| `void` | Function return annotation only |
| `T \| U` | Union (no `null` type member; prefer `str \| void`) |
| `{ id: int }` | Open object shape |
| `exact { id: int }` | Closed object shape |
| `fn(int) -> int` | Function type |
| `class` / `interface` | Nominal types |

Runtime checks on declare, assign, argument bind, and return. See [Language semantics — Types](/language-semantics#types).

---

## Statements

Compact catalog. Semantics and edge cases are in the contract.

```echo skip
name: str = "Echo";
const count: int = 0;
name = "Echo 2";
[a: int, b: int] = pair;
{ id: int, name: str } = user;
{ id as userId: int } = user;
{ id: int, rest: dynamic... } = user;
if cond { ... }
switch x { 0 { ... } else { ... } }
while cond { ... }
for i: int in 0..10 { ... }
foreach item: str in items { ... }
fn greet(name: str) { ... }
fn lock(const xs: list) { ... }
class Point {
    new { x: int = 0; y: int = 0; }
    fn origin() -> Point { return Point {}; }
    fn length(this) -> int { return this.x * this.x + this.y * this.y; }
}
interface Named { fn name(this) -> str; }
class User implements Named {
    new { label: str; }
    fn name(this) -> str { return this.label; }
}
use name;
use mut count;
watch count;
return;
break;
continue;
```

---

## Expressions and operators

Arithmetic, comparison, logical, assignment, and compound assignment: [Operators](/reference/operators).

Ranges as values (`0...10`, `0..10`, optional `by`) and loops: [Loops](/reference/loops-reference).

String interpolation `${expr}` inside string literals — see [Language semantics](/language-semantics) and [Strings (library)](/library/string).

---

## Functions

```echo skip
fn name(a: int) { ... }
fn name(a: int) -> int { ... }
fn square(x: int) => x * x;
fn add(a: int, b: int = 0) -> int { return a + b; }
fn sum(parts: int...) -> int { ... }
```

If a function contains `return`, it must declare a return type. Named functions, lambdas, standalone builtins, and bound methods are values (0.7.3).

---

## Scope: `use`, `mut`, `watch`

Lexical scope; `use` / `use mut` for outer bindings; `watch` for observation. Contract: [Language semantics](/language-semantics). Guide: [Scope, use, and watch](/core-concepts/scope-use-watch).

---

## Classes and interfaces

Nominal `class` with `new { ... }` fields, instance methods (`this`), type methods, unbound methods (`Point.length(p)`), and optional `interface` / `implements`. No inheritance (`extends`).

---

## Modules

```echo skip
export add;
import add from "lib/math";
import stdOk from "std/meta";
```

Paths: sibling, `./…`, `../…`, nested `"lib/math"`, reserved `"std/…"`. Full rules: [Module semantics](/module-semantics).

---

## Failure

Abort is the default. Recovery is inquiry (`fileExists`, …) and `*Or` twins (`readFileOr`, …), not `try` / `catch`. See [Failure model](/failure-model).

---

## Execution and CLI

Run a file, REPL, `check`, `test`, `fmt`, `lint`, `builtins`, `std`, `lsp`, `ide`: [CLI and execution](/reference/cli-and-execution-model).

---

## See also

- [Library index](/library/index)
- [Error codes](/errors-diagnostics/errors-and-troubleshooting)
- [Known limitations](/errors-diagnostics/known-limitations)
