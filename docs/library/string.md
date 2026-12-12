# Strings

Standalone calls and method form on values where noted. Variadic builtins (`say`, `eprint`, `format`, `pathJoin`) do not take keyword arguments. Other builtins accept kwargs by parameter name, same as user `fn`s.

Bare builtin names are function values (0.7.3). Host-denied builtins are still values; **calling** them still aborts.

This page is part of the [Library index](/library/index).


---

### `trim`

**Signature:** `trim()`

**Forms:** standalone · method

**Parameters:** `trim()`

**Returns:** Returns a new string with leading and trailing whitespace removed.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
say("  echo  ".trim());    // echo
```


---

### `upperCase`

**Signature:** `upperCase()`

**Forms:** standalone · method

**Parameters:** `upperCase()`

**Returns:** Returns a new string with all characters converted to uppercase.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
say("hello".upperCase());    // HELLO
```


---

### `lowerCase`

**Signature:** `lowerCase()`

**Forms:** standalone · method

**Parameters:** `lowerCase()`

**Returns:** Returns a new string with all characters converted to lowercase.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
say("ECHO".lowerCase());    // echo
```


---

### `length`

**Signature:** `length()`

**Forms:** standalone · method

**Parameters:** `length()`

**Returns:** Returns the number of Unicode code points in a string, or the number of elements in a list. Indexing and `reverse()` also count code points, not grapheme clusters, so a combining mark is its own unit.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
say("Echo".length());         // 4
say([1, 2, 3].length());      // 3
```


---

### `reverse`

**Signature:** `reverse()`

**Forms:** standalone · method

**Parameters:** `reverse()`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** On a string, returns a new string reversed by Unicode code point. Combining marks stay separate, so Devanagari text can change order within a cluster. On a list, reverses the list **in place** and returns it.

**Example:**

```echo
say("echo".reverse());        // ohce

nums: list = [1, 2, 3];
nums.reverse();
say(nums);                    // [3, 2, 1]
```


---

### `split`

**Signature:** `split(separator)`

**Forms:** standalone · method

**Parameters:** `split(separator)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Splits a string on a non-empty separator and returns a list of strings.

**Example:**

```echo
say("a,b,c".split(","));    // [a, b, c]
```


---

### `replace`

**Signature:** `replace(old, new)`

**Forms:** standalone · method

**Parameters:** `replace(old, new)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Replaces every non-overlapping occurrence of `old` with `new`. `old` must be a non-empty string.

**Example:**

```echo
say("foo foo".replace("foo", "bar"));    // bar bar
```


---

### `contains`

**Signature:** `contains(part)`

**Forms:** standalone · method

**Parameters:** `contains(part)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** On a string, reports whether `part` occurs. On a list, reports whether a value is present using Echo `==`. Empty string `part` is `true`.

**Example:**

```echo
say("echo".contains("ch"));    // true
say([1, 2].contains(2));       // true
```


---

### `slice`

**Signature:** `slice(start, end)`

**Forms:** standalone · method

**Parameters:** `slice(start, end)`

**Returns:** Returns a new string or list from `start` up to but not including `end`. Both bounds must be integers in range. `slice(0, value.length())` copies the whole sequence. Slice syntax matches that: `xs[1:3]`, `xs[1:]`, `xs[:3]`, and `xs[:]` (omitted start is `0`, omitted end is `length`).

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
say("Echo".slice(1, 3));       // ch
say([1, 2, 3, 4].slice(1, 3)); // [2, 3]
say([1, 2, 3, 4][1:3]);        // [2, 3]
say([1, 2, 3, 4][1:]);         // [2, 3, 4]
say([1, 2, 3, 4][:2]);         // [1, 2]
say([1, 2, 3, 4][:]);          // [1, 2, 3, 4]
```


---

### `startsWith`

Also documents: `endsWith`.

**Signature:** `startsWith(prefix) · endsWith(suffix)`

**Forms:** standalone · method

**Parameters:** `startsWith(prefix)`, `endsWith(suffix)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Reports whether a string begins or ends with the given string. The argument must be a string. An empty prefix or suffix is `true`.

**Example:**

```echo
say("echo".startsWith("ec"));    // true
say("echo".endsWith("ho"));      // true
```

**See also:** [`endsWith`](#endsWith)


---

### `indexOf`

Also documents: `lastIndexOf`.

**Signature:** `indexOf(part) · lastIndexOf(part)`

**Forms:** standalone · method

**Parameters:** `indexOf(part)`, `lastIndexOf(part)`

**Returns:** Returns the first or last index of `part` in a string, or `-1` if it is missing. `part` must be a string. An empty `part` is `0` / the string length.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
say("echo echo".indexOf("ch"));         // 1
say("echo echo".lastIndexOf("echo"));   // 5
say("echo".indexOf("x"));               // -1
```

**See also:** [`lastIndexOf`](#lastIndexOf)


---

### `repeat`

**Signature:** `repeat(n)`

**Forms:** standalone · method

**Parameters:** `repeat(n)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Repeats the string `n` times. `n` must be a non-negative integer (`bool` is a type error).

**Example:**

```echo
say("ab".repeat(3));    // ababab
```


---

### `padStart`

Also documents: `padEnd`.

**Signature:** `padStart(width, fill) · padEnd(width, fill)`

**Forms:** standalone · method

**Parameters:** `padStart(width, fill)`, `padEnd(width, fill)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Pads the string to `width` using `fill`. `width` must be a non-negative integer. `fill` must be a non-empty string and is repeated as needed. If the string is already at least `width`, the original is returned.

**Example:**

```echo
say("5".padStart(3, "0"));    // 005
say("5".padEnd(3, "0"));      // 500
```

**See also:** [`padEnd`](#padEnd)


---

### `replaceFirst`

**Signature:** `replaceFirst(old, new)`

**Forms:** standalone · method

**Parameters:** `replaceFirst(old, new)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Replaces the first non-overlapping occurrence of `old` with `new`. `old` must be a non-empty string.

**Example:**

```echo
say("foo foo".replaceFirst("foo", "bar"));    // bar foo
```


---

### `join`

**Signature:** `join(separator)`

**Forms:** standalone · method

**Parameters:** `join(separator)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Joins a list of strings with `separator` and returns a string. `separator` may be empty. An empty list is `""`. Non-string items or a non-string separator are type errors.

**Example:**

```echo
say(["a", "b", "c"].join(","));    // a,b,c
say(join(["x", "y"], ""));         // xy
```


---

### `format`

**Signature:** `format(...)`

**Forms:** standalone (variadic; no keyword arguments)

**Parameters:** `format(...)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Performs template string substitution. Use `{}` for sequential placeholders, `{0}`, `{1}`, ... for positional ones, or `{name}` for named ones filled from a trailing hash. To include literal braces, use doubled braces in the format template.

**Example:**

```echo
say("Hello, {}!".format("Echo"));           // Hello, Echo!
say("{0} + {1} = {2}".format(1, 2, 3));    // 1 + 2 = 3
say("Hello, {name}!".format({ name: "Echo" }));  // Hello, Echo!
say("{0} scored {points}".format("Ada", { points: 42 }));
say("{{literal braces}}".format());         // {literal braces}
```
