# Numbers

Standalone calls and method form on values where noted. Variadic builtins (`say`, `eprint`, `format`, `pathJoin`) do not take keyword arguments. Other builtins accept kwargs by parameter name, same as user `fn`s.

Bare builtin names are function values (0.7.3). Host-denied builtins are still values; **calling** them still aborts.

This page is part of the [Library index](/library/index).


---

### `abs`

**Signature:** `abs(n)`

**Forms:** standalone · method

**Parameters:** `abs(n)`

**Returns:** Returns the absolute value. `n` must be `int` or `float` (`bool` is a type error). An `int` stays an `int`; a `float` stays a `float`.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
import abs from "std/math";
say(abs(-3));      // 3
say(abs(-3.5));    // 3.5
```


---

### `min`

Also documents: `max`.

**Signature:** `min(a, b) · max(a, b)`

**Forms:** standalone · method

**Parameters:** `min(a, b)`, `max(a, b)`

**Returns:** Returns the lesser or greater of two numbers. Mixed `int` / `float` is allowed. `bool` is a type error.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
import min from "std/math";
import max from "std/math";
say(min(2, 5));      // 2
say(max(2, 5));      // 5
say(min(1.5, 1));    // 1
```

**See also:** [`max`](#max)


---

### `floor`

Also documents: `ceil`.

**Signature:** `floor(n) · ceil(n)`

**Forms:** standalone · method

**Parameters:** `floor(n)`, `ceil(n)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Rounds toward `-∞` or `+∞` and returns an `int`. `n` must be `int` or `float` (`bool` is a type error).

**Example:**

```echo
import floor from "std/math";
import ceil from "std/math";
say(floor(3.2));     // 3
say(ceil(3.2));      // 4
say(floor(-3.2));    // -4
```

**See also:** [`ceil`](#ceil)


---

### `random`

**Signature:** `random()`

**Forms:** standalone

**Parameters:** `random()`

**Returns:** Returns a `float` in `[0, 1)`. Takes no arguments.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
import random from "std/random";
n: float = random();
```


---

### `randomInt`

**Signature:** `randomInt(min, max)`

**Forms:** standalone · method

**Parameters:** `randomInt(min, max)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Inclusive integer in `[min, max]`. Both bounds are `int` (not `bool`). `min` must be `<= max`.

**Example:**

```echo
import randomInt from "std/random";
n: int = randomInt(1, 6);
```
