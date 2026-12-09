# Conversion

Standalone calls and method form on values where noted. Variadic builtins (`say`, `eprint`, `format`, `pathJoin`) do not take keyword arguments. Other builtins accept kwargs by parameter name, same as user `fn`s.

Bare builtin names are function values (0.7.3). Host-denied builtins are still values; **calling** them still aborts.

This page is part of the [Library index](/library/index).


---

### `asInt`

**Signature:** `asInt()`

**Forms:** standalone · method

**Parameters:** `asInt()`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Converts the value to an `int`. Can be called as a method or standalone.
`bool`, `null`, lists, hashes, and non-integer strings are type errors.

**Example:**

```echo
n: int = "42".asInt();
say(n + 1);        // 43
say(asInt(3.9));   // 3
```


---

### `asIntOr`

**Signature:** `asIntOr(fallback)`

**Forms:** standalone · method

**Parameters:** `asIntOr(fallback)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Same conversion as `asInt`, but unparseable strings, `null`, lists, and hashes return `fallback`. `bool` is still a type error. `asInt` still aborts.

**Example:**

```echo
n: int = asIntOr("abc", 0);    // 0
say(" 42 ".asIntOr(0));        // 42
```


---

### `asFloat`

**Signature:** `asFloat()`

**Forms:** standalone · method

**Parameters:** `asFloat()`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Converts the value to a `float`.

**Example:**

```echo
f: float = "3.14".asFloat();
say(f);            // 3.14
say(asFloat(7));   // 7.0
```


---

### `asFloatOr`

**Signature:** `asFloatOr(fallback)`

**Forms:** standalone · method

**Parameters:** `asFloatOr(fallback)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Same conversion as `asFloat`, but unparseable strings, `null`, lists, and hashes return `fallback`. `bool` is still a type error. `asFloat` still aborts.

**Example:**

```echo
f: float = asFloatOr("nope", 0.0);    // 0.0
say("3.5".asFloatOr(0.0));            // 3.5
```


---

### `asBool`

**Signature:** `asBool()`

**Forms:** standalone · method

**Parameters:** `asBool()`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Converts the value to a `bool` using Python truthiness rules (`0`, `""`, `null`, `[]`, `{}` are falsy).

**Example:**

```echo
say(0.asBool());      // false
say("hi".asBool());   // true
say(asBool(null));    // false
```


---

### `asString`

**Signature:** `asString()`

**Forms:** standalone · method

**Parameters:** `asString()`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Converts the value to a `str` using Echo's stringification rules (`true`/`false`/`null` are lowercase, nested strings in lists/hashes are quoted).

**Example:**

```echo
say(true.asString());      // true
say(42.asString());        // 42
say([1, 2].asString());    // [1, 2]
```


---

### `type`

**Signature:** `type()`

**Forms:** standalone · method

**Parameters:** `type()`

**Returns:** Returns the Echo type name of the value as a `str`. Possible values: `"int"`, `"float"`, `"str"`, `"bool"`, `"list"`, `"hash"`, `"dynamic"`.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
say(42.type());           // int
say("hello".type());      // str
say([].type());           // list
say(type(true));          // bool
```


---

### `default`

**Signature:** `default(fallback)`

**Forms:** standalone · method

**Parameters:** `default(fallback)`

**Returns:** Returns the value itself if it is truthy; otherwise returns `fallback`. Uses Python truthiness.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
x: dynamic = null;
say(x.default("guest"));    // guest

y: int = 5;
say(y.default(0));          // 5
```
