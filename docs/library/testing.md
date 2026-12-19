# Testing

Standalone calls and method form on values where noted. Variadic builtins (`say`, `eprint`, `format`, `pathJoin`) do not take keyword arguments. Other builtins accept kwargs by parameter name, same as user `fn`s.

Bare builtin names are function values (0.7.3). Host-denied builtins are still values; **calling** them still aborts.

This page is part of the [Library index](/library/index).


---

### `assert`

**Signature:** `assert(cond, message)`

**Forms:** standalone

**Parameters:** `assert(cond, message)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Aborts with an Echo error when `cond` is falsy. `message` must be a `str`. Truthy values continue.

**Example:**

```echo check
import fileExists from "std/fs";
assert(fileExists("notes.txt"), "missing notes");
```


---

### `expect`

**Signature:** `expect(cond, message)`

**Forms:** standalone

**Parameters:** `expect(cond, message)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** `cond` must be a `bool`. `message` must be a `str`. Under `elang test`, a false condition records failure **E2826** and the unit continues. Outside `elang test` it aborts like `assert`. Type errors (non-bool condition, non-string message) always abort.

**Example:**

```echo
expect(1 + 1 == 2, "add");
```


---

### `expectEq`

Also documents: `expectNeq`.

**Signature:** `expectEq(left, right, message) · expectNeq(left, right, message)`

**Forms:** standalone

**Parameters:** `expectEq(left, right, message)`, `expectNeq(left, right, message)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Compare with Echo `==`. `message` must be a `str`. Mismatch (or unexpected equality) records **E2827** / **E2828** and continues under `elang test`; outside `elang test` it aborts. The diagnostic includes `expected …, got …`.

**Example:**

```echo
expectEq(1 + 1, 2, "add");
expectNeq("a", "b", "distinct");
```

**See also:** [`expectNeq`](#expectNeq)


---

### `fail`

**Signature:** `fail(message)`

**Forms:** standalone

**Parameters:** `fail(message)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Always aborts with an Echo error. `message` must be a `str`. Same diagnostic shape as `assert` (code `E2825`). Not recoverable. No `*Or` twin.

**Example:**

```echo error=E2825
fail("unsupported shape");
```
