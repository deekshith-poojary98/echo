# Operators

Normative behavior for Echo operators. Related type rules: [Language semantics](/language-semantics). Precedence is listed lowest → highest binding at the end of this page.

## Catalog

| Class | Operators |
| --- | --- |
| Assignment | `=` `+=` `-=` `*=` `/=` `%=` |
| Logical or | `\|\|` |
| Logical and | `&&` |
| Equality | `==` `!=` |
| Relational | `<` `>` `<=` `>=` |
| Additive | `+` `-` |
| Multiplicative | `*` `/` `%` |
| Unary | `!` `-` (unary) |
| Member / call / index | `.` `()` `[]` |

Type-position `|` joins union members (`int | str`). It is not the boolean `||` operator.

---

## Arithmetic

**Operators:** `+` `-` `*` `/` `%` · unary `-`

**Notes:**

- `"a" + "b"` and `[1] + [2]` concatenate. Mixed `str + int` is a type error.
- If both operands of `/` are `int`, the result is `int` truncated toward zero.
- `%` follows truncation-toward-zero for ints and floats alike: the result takes the sign of the left operand (`-7 % 2` is `-1`, `-7.0 % 2.0` is `-1.0`, `7.5 % 2` is `1.5`). If either operand is a `float`, the result is a `float`.
- Division or modulo by zero **aborts**.

**Example:**

```echo
say(7 / 3);
say(7 / -3);
say(7 % 3);
```

```text
2
-2
1
```

---

## Comparison

**Operators:** `==` `!=` `<` `>` `<=` `>=`

**Notes:**

- `true == 1` is `false` (`bool` is not an `int`).
- Lists and hashes compare structurally.
- Ordering on non-orderable combinations is a type / runtime error per the semantics contract.

---

## Logical

**Operators:** `&&` `||` `!`

**Notes:**

- `&&` and `||` **short-circuit**.
- Operands follow Echo truthiness for control use; prefer explicit `bool` in typed APIs.

---

## Assignment

**Operators:** `=` · compound `+=` `-=` `*=` `/=` `%=`

**Notes:**

- Compound assign follows the same type and mutability rules as `x = x + y`.
- Valid on locals, `use mut` bindings, index targets (`arr[i] = value`, `grid[r][c] = value`), and class fields (`this.x += 1`).
- `const` bindings reject reassignment and compound assign (**E3201**).

---

## Precedence (low → high)

1. Assignment (`=` and compounds) — right-associative
2. `||`
3. `&&`
4. `==` `!=`
5. `<` `>` `<=` `>=`
6. `+` `-` (binary)
7. `*` `/` `%`
8. Unary `!` `-`
9. Call, index, member access

Use parentheses when mixing assignment-like readability with boolean chains.

---

## See also

- [Loops](/reference/loops-reference)
- [Language index](/reference/language-reference)
- [Language semantics](/language-semantics)
