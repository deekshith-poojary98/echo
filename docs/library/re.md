# Regex

Standalone calls and method form on values where noted. Variadic builtins (`say`, `eprint`, `format`, `pathJoin`) do not take keyword arguments. Other builtins accept kwargs by parameter name, same as user `fn`s.

Bare builtin names are function values (0.7.3). Host-denied builtins are still values; **calling** them still aborts.

This page is part of the [Library index](/library/index).


---

### `regexMatch`

Also documents: `regexFind`, `regexReplace`, `regexSplit`.

**Signature:** `regexMatch(pattern) · regexFind(pattern) · regexReplace(pattern, replacement) · regexSplit(pattern)`

**Forms:** standalone · method

**Parameters:** `regexMatch(pattern)`, `regexFind(pattern)`, `regexReplace(pattern, replacement)`, `regexSplit(pattern)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Thin Python-`re` wrappers for scripting. Patterns are strings. Invalid patterns abort (**E2850**).

- `regexMatch` — `true` if the pattern matches anywhere
- `regexFind` — first match as a string, or `null`
- `regexReplace` — replace all matches; backrefs like `\1` work in the replacement
- `regexSplit` — split into a list of strings

**Example:**

```echo
import regexMatch from "std/re";
import regexFind from "std/re";
import regexReplace from "std/re";
import regexSplit from "std/re";
say(regexMatch("hello 42", "\\d+"));           // true
say(regexFind("hello 42", "\\d+"));            // 42
say(regexReplace("a1b2", "\\d", "X"));         // aXbX
say(regexSplit("a,b,c", ","));                 // ["a", "b", "c"]
say("abc123".regexFind("[0-9]+"));             // 123
```

**See also:** [`regexFind`](#regexFind), [`regexReplace`](#regexReplace), [`regexSplit`](#regexSplit)
