# Hashes

Standalone calls and method form on values where noted. Variadic builtins (`say`, `eprint`, `format`, `pathJoin`) do not take keyword arguments. Other builtins accept kwargs by parameter name, same as user `fn`s.

Bare builtin names are function values (0.7.3). Host-denied builtins are still values; **calling** them still aborts.

This page is part of the [Library index](/library/index).


---

### `has`

**Signature:** `has(key)`

**Forms:** standalone · method

**Parameters:** `has(key)`

**Returns:** Returns `true` if the hash has `key`. The key must be a `str`.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
say({ name: "Ada" }.has("name"));    // true
```


---

### `keys`

**Signature:** `keys()`

**Forms:** standalone · method

**Parameters:** `keys()`

**Returns:** Returns a list of all keys in insertion order.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
user: hash = { name: "Ada", role: "admin" };
say(user.keys());    // [name, role]
```


---

### `values`

**Signature:** `values()`

**Forms:** standalone · method

**Parameters:** `values()`

**Returns:** Returns a list of all values in insertion order.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
user: hash = { name: "Ada", role: "admin" };
say(user.values());    // [Ada, admin]
```


---

### `mapValues`

**Signature:** `mapValues(f)`

**Forms:** standalone · method

**Parameters:** `mapValues(f)`

**Returns:** Returns a **new** hash with the same keys. Unary `f` is called with each value. Empty hash returns `{}`. Does not mutate the input. A callback that aborts aborts the call. Preserves insertion order. Hash only.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Standalone keyword form:

**Example:**

```echo
fn double(x: int) -> int {
    return x * 2;
}

scores: hash = { a: 1, b: 2 };
say(scores.mapValues(double));    // {"a": 2, "b": 4}
say(mapValues(scores, fn(x: int) -> int { return x + 1; }));
```
```echo
fn double(x: int) -> int {
    return x * 2;
}
scores: hash = { a: 1, b: 2 };
say(mapValues(items: scores, f: double));
```


---

### `pairs`

**Signature:** `pairs()`

**Forms:** standalone · method

**Parameters:** `pairs()`

**Returns:** Returns a list of `[key, value]` pairs in insertion order.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
user: hash = { name: "Ada", score: 99 };
say(user.pairs());    // [[name, Ada], [score, 99]]
```


---

### `ensure`

**Signature:** `ensure(key, default)`

**Forms:** standalone · method

**Parameters:** `ensure(key, default)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** If `key` is missing, sets it to `default` and returns `default`. If present, returns the current value unchanged.

**Example:**

```echo
counts: hash = {};
counts["a"] = counts.ensure("a", 0) + 1;
counts["a"] = counts.ensure("a", 0) + 1;
say(counts);    // {"a": 2}
```


---

### `take`

**Signature:** `take(key)`

**Forms:** standalone · method

**Parameters:** `take(key)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Removes the entry with `key` from the hash and returns `[key, value]` as a list.

**Example:**

```echo
user: hash = { name: "Ada", temp: true };
removed: list = user.take("temp");
say(removed);    // [temp, true]
say(user);       // {"name": "Ada"}
```


---

### `take_last`

**Signature:** `take_last()`

**Forms:** standalone · method

**Parameters:** `take_last()`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Removes the most recently inserted key-value pair and returns `[key, value]` as a list.

**Example:**

```echo
h: hash = { a: 1, b: 2, c: 3 };
last: list = h.take_last();
say(last);    // [c, 3]
say(h);       // {"a": 1, "b": 2}
```


---

### `wipe`

**Signature:** `wipe()`

**Forms:** standalone · method

**Parameters:** `wipe()`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Removes all entries from the hash, leaving it empty. Mutates in place.

**Example:**

```echo
h: hash = { a: 1, b: 2 };
h.wipe();
say(h);    // {}
```


---

### `merge`

**Signature:** `merge(other)`

**Forms:** standalone · method

**Parameters:** `merge(other)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Copies all key-value pairs from `other` into the hash, overwriting any existing keys. Mutates in place.

**Example:**

```echo
a: hash = { x: 1, y: 2 };
b: hash = { y: 99, z: 3 };
a.merge(b);
say(a);    // {"x": 1, "y": 99, "z": 3}
```


---

### `clone`

**Signature:** `clone()`

**Forms:** standalone · method

**Parameters:** `clone()`

**Returns:** Returns a **deep** copy of the hash (nested lists/hashes copied recursively).

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Class instances also support `.clone()` (new instance, deep-copied fields).

**Example:**

```echo
original: hash = { name: "Ada" };
copy: hash = original.clone();
copy["name"] = "Echo";
say(original["name"]);    // Ada
say(copy["name"]);        // Echo
```
