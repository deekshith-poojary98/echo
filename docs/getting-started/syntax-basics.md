# Syntax Basics

::: tip Learning Echo from scratch?
Start with [Lesson 1](/learn/first-program). This page is a compact syntax checklist for people who already know how to run Echo.
:::

A trailing `;` is optional when a newline ends the statement. Blocks use `{ }`. Method calls chain with `.`.

## Basic Example

```echo
name: str = "Echo";

if name == "Echo" {
    say(name.upperCase());
}
```

## Output

```text
ECHO
```

## How It Works

```echo
value: int = 10;
value = value + 1;

if value > 10 {
    say("big");
} else {
    say("small");
}
```

#### Output

```text
big
```

- A trailing `;` is optional when a newline ends the statement, unless the next line starts with `[` or `(` (which continues the expression as indexing or a call). The formatter still writes `;`.
- `if`, `while`, `for`, `foreach`, and block-form `fn` use braces and do not take a trailing semicolon.
- Whitespace is mostly ignored outside tokens.
- Newlines improve readability; they are not syntax.
- Method chaining works on values that expose methods.

### Interactive input (needs stdin)

`ask` reads a line from standard input. Run this interactively (or pipe a line in). As a non-interactive file with no stdin it aborts with **E2824** (`end of input`):

```echo check
name: str = ask("Name: ").trim().upperCase();
say(name);
```

## Common Mistakes

### Python-style bare blocks

```echo error=E0001
while true
    say("loop");
```

### Two statements on one line (or a next line starting with `[` or `(`)

A newline can end a statement, so `;` may be omitted there. Two statements on the same line still need `;` between them, and a line before `[...]` or `(...)` needs `;` so Echo does not read the next line as indexing or a call:

```echo
name: str = "Echo"; age: int = 1
xs: list = [1];
[a: int] = xs
say(name, age, a)
```

#### Output

```text
Echo 1 1
```

### Treating `.` as property access on non-class values

On ordinary values (numbers, strings, lists, hashes, …), `a.b` is not field access — with `(...)` it is a method call (`name.upperCase()`).

Class instances are different: field and property access work (`p.x`, getters/setters). See [Variables and Types](/getting-started/variables-and-types#classes-nominal) and [Classes and Interfaces](/examples/classes-and-interfaces).

## Related

- [Variables and Types](/getting-started/variables-and-types)
- [Operators](/reference/operators)
- [Control Flow](/getting-started/control-flow)
