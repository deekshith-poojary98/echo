# I/O

Standalone calls and method form on values where noted. Variadic builtins (`say`, `eprint`, `format`, `pathJoin`) do not take keyword arguments. Other builtins accept kwargs by parameter name, same as user `fn`s.

Bare builtin names are function values (0.7.3). Host-denied builtins are still values; **calling** them still aborts.

This page is part of the [Library index](/library/index).


---

### `say`

**Signature:** `say(...)`

**Forms:** standalone (variadic; no keyword arguments)

**Parameters:** `say(...)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Writes values to stdout, space-separated, with a trailing newline. Any type.

**Example:**

```echo
say("Echo", true, null);
say([1, 2, 3]);
```
```text
Echo true null
[1, 2, 3]
```


---

### `eprint`

**Signature:** `eprint(...)`

**Forms:** standalone (variadic; no keyword arguments)

**Parameters:** `eprint(...)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Same as `say`, but writes to stderr. Variadic. No keyword arguments.

**Example:**

```echo
eprint("missing file");
```


---

### `trace`

**Signature:** `trace(value)`

**Forms:** standalone · method

**Parameters:** `trace(value)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Prints a debug line to stdout and returns `value` unchanged. Useful for inspecting expressions without changing control flow. Method form works on any value.

Inside a call, the frame name is shown (`in bump`). Not a stepper.

**Example:**

```echo
say(trace(1 + 2));
say("hi".trace());
```
```text
TRACE: 3 (in global) at <file>:line:col
3
TRACE: hi (in global) at <file>:line:col
hi
```


---

### `ask`

**Signature:** `ask(prompt)`

**Forms:** standalone

**Parameters:** `ask(prompt)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Prints `prompt`, reads one stdin line, returns `str`.

**Example:**

```echo check
name: str = ask("Enter your name: ");
say("Hello,", name);
```
```text
Enter your name: Ada
Hello, Ada
```


---

### `readLine`

**Signature:** `readLine()`

**Forms:** standalone

**Parameters:** `readLine()`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Reads one line from stdin with no required prompt. EOF aborts with an Echo error. Takes no arguments.

**Example:**

```echo check
line: str = readLine();
```


---

### `wait`

**Signature:** `wait(seconds)`

**Forms:** standalone

**Parameters:** `wait(seconds)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Sleeps that many seconds. `int` or `float`. Also `import wait from "std/time"` (**2.1.6**).

**Example:**

```echo
import wait from "std/time";
say("Starting...");
wait(2);
say("Done.");
```
