# Time

Standalone calls and method form on values where noted. Variadic builtins (`say`, `eprint`, `format`, `pathJoin`) do not take keyword arguments. Other builtins accept kwargs by parameter name, same as user `fn`s.

Bare builtin names are function values (0.7.3). Host-denied builtins are still values; **calling** them still aborts.

This page is part of the [Library index](/library/index).


---

### `now`

**Signature:** `now()`

**Forms:** standalone

**Parameters:** `now()`

**Returns:** Returns the current unix time as an `int` number of seconds. Takes no arguments. Also `import now from "std/time"` (**2.1.6**).

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
import now from "std/time";
stamp: int = now();
```


---

### `formatTime`

Also documents: `parseTime`.

**Signature:** `formatTime(secs, pattern) · parseTime(text, pattern)`

**Forms:** standalone · method

**Parameters:** `formatTime(secs, pattern)`, `parseTime(text, pattern)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** UTC format and parse for unix seconds. Patterns use Python `strftime` / `strptime`. Naive parse results are treated as UTC. No date object type and no local-timezone calendars.

Bad types or invalid text/pattern → **E2851**.

**Example:**

```echo
import formatTime from "std/time";
import parseTime from "std/time";
stamp: int = parseTime("2020-01-02T03:04:05Z", "%Y-%m-%dT%H:%M:%SZ");
say(formatTime(stamp, "%Y-%m-%d"));
say(stamp.formatTime("%H:%M"));
```

**See also:** [`parseTime`](#parseTime)


---

### `days`

Also documents: `hours`, `minutes`.

**Signature:** `days(n) · hours(n) · minutes(n)`

**Forms:** standalone · method

**Parameters:** `days(n)`, `hours(n)`, `minutes(n)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Duration helpers that return seconds as `int`. `n` must be an `int`.

**Example:**

```echo
import now from "std/time";
import days from "std/time";
import hours from "std/time";
import minutes from "std/time";
later: int = now() + hours(2) + minutes(30);
say(days(1));   // 86400
```

**See also:** [`hours`](#hours), [`minutes`](#minutes)
