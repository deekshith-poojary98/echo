# Loops

Normative loop forms. Control-flow context: [Language semantics](/language-semantics). Range helpers: [`rangeList`](/library/list#rangeList), [`rangeListInclusive`](/library/list#rangeListInclusive).

## Catalog

| Form | Role |
| --- | --- |
| `while cond { ... }` | Repeat while truthy |
| `for i: int in start..end` | Inclusive numeric loop (no list alloc) |
| `for i: int in start...end` | Exclusive numeric loop (no list alloc) |
| `for i: int in start...end by step` | Stepped numeric loop |
| `foreach x: T in xs { ... }` | Iterate `list` elements or `hash` keys |
| `break` / `continue` | Only valid inside a loop body |

---

### `while`

**Signature:** `while condition { statements }`

**Parameters:** `condition` — evaluated each iteration; body runs while truthy.

**Aborts:** only if the condition or body aborts.

**Notes:** No loop variable. Prefer `for` / `foreach` when indexing a range or collection.

**Example:**

```echo
n: int = 3;
while n > 0 {
    say(n);
    n = n - 1;
}
```

---

### `for` (numeric)

**Signature:** `for i: int in start..end by step { ... }` · `for i: int in start...end by step { ... }`

**Parameters:**

- Loop variable must be declared `int`.
- `..` inclusive end; `...` exclusive end.
- Optional `by step`; omitted step is `1`.
- Start, end, and step convert to `int` at runtime.

**Aborts:** `by 0` aborts (**E2702**). Body / conversion errors abort as usual.

**Notes:** Dedicated numeric `for` does **not** allocate a list. Empty iteration when the range would not run (same emptiness rules as `rangeList` / `rangeListInclusive`).

**Example:**

```echo
for i: int in 0..3 {
    say(i);
}
for i: int in 0...6 by 2 {
    say(i);
}
```

---

### Range expressions (values)

**Signature:** `start...end` · `start..end` · optional `by step`

**Returns:** `list` of `int` (allocating), matching `rangeList` / `rangeListInclusive` for step `1`.

**Notes:**

- `for i: int in 0...10` stays the non-allocating loop.
- `foreach i: int in 0...10` iterates the **allocated** list value.
- Slice syntax stays colon (`xs[1:4]`). `xs[0...10]` indexes with a list and is a type error.

**Example:**

```echo
xs: list = 0...5;          // [0, 1, 2, 3, 4]
ys: list = 0..5;           // [0, 1, 2, 3, 4, 5]
zs: list = 0...10 by 2;
```

---

### `foreach`

**Signature:** `foreach item: T in iterable { ... }`

**Parameters:**

- `iterable` — runtime `list`, or `hash` (iterates keys as `str`).
- `item: T` — each element is checked against `T`.

**Aborts:** type mismatch on an element; errors from the body; invalid iterable type.

**Snapshot rule:** `foreach` walks a **snapshot** taken when the loop starts (the list's items, or the hash's keys). Changing the collection in the body does not change which items are visited and is never an error: pushing onto the list does not extend the loop, and removing or adding hash entries does not skip keys or raise. Both runtimes behave this way. The snapshot is shallow, so mutating an item that is itself a list or hash is visible in later iterations.

**Example:**

```echo
nums: list = [1, 2, 3];
foreach n: int in nums {
    say(n);
}

xs: list = [1, 2, 3];
foreach v: int in xs { xs.push(v) }
say(xs);    // [1, 2, 3, 1, 2, 3]: three iterations, then the loop ends
```

---

### `break` / `continue`

**Signature:** `break;` · `continue;`

**Aborts:** used outside a loop — compile / analyze error.

**Notes:** Only valid inside loop bodies (`while`, `for`, `foreach`).

---

## Common mistakes

- `for i: str in 0..10` — loop variable must be `int`
- `break;` / `continue;` outside a loop
- `by 0` — aborts (**E2702**)
- Expecting `for i: int in 0...n` to allocate (it does not; the range *expression* does)

## See also

- [Operators](/reference/operators)
- [Language index](/reference/language-reference)
- [Control flow (guide)](/getting-started/control-flow)
