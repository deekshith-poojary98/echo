# JSON and YAML

Standalone calls and method form on values where noted. Variadic builtins (`say`, `eprint`, `format`, `pathJoin`) do not take keyword arguments. Other builtins accept kwargs by parameter name, same as user `fn`s.

Bare builtin names are function values (0.7.3). Host-denied builtins are still values; **calling** them still aborts.

This page is part of the [Library index](/library/index).


---

### `parseJson`

Also documents: `parseJsonOr`, `writeJson`.

**Signature:** `parseJson(text) · parseJsonOr(text, fallback) · writeJson(value)`

**Forms:** standalone · method

**Parameters:** `parseJson(text)`, `parseJsonOr(text, fallback)`, `writeJson(value)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** JSON objects become hashes, arrays become lists, whole numbers become `int`, other finite numbers become `float`. Invalid JSON and non-finite floats abort `parseJson`. `parseJsonOr` returns `fallback` for invalid JSON. Non-string text is a type error for both.

**Example:**

```echo
import parseJson from "std/json";
import parseJsonOr from "std/json";
import writeJson from "std/json";
data: dynamic = parseJson("{\"n\": 1}");
maybe: dynamic = parseJsonOr("{", null);
say(writeJson(data));
```

**See also:** [`parseJsonOr`](#parseJsonOr), [`writeJson`](#writeJson)


---

### `yamlParse`

Also documents: `yamlParseOr`, `yamlWrite`.

**Signature:** `yamlParse(text) · yamlParseOr(text, fallback) · yamlWrite(value)`

**Forms:** standalone · method

**Parameters:** `yamlParse(text)`, `yamlParseOr(text, fallback)`, `yamlWrite(value)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** YAML mappings become hashes, sequences become lists, whole numbers become `int`, other finite numbers become `float`, timestamps become ISO strings. Invalid YAML or bad types abort `yamlParse` with **E2855**. `yamlParseOr` returns `fallback` for invalid YAML; non-string text is still a type error. Also `import … from "std/yaml"`.

**Example:**

```echo
import yamlParse from "std/yaml";
import yamlParseOr from "std/yaml";
import yamlWrite from "std/yaml";
data: dynamic = yamlParse("n: 1\nok: true");
maybe: dynamic = yamlParseOr(": [", null);
say(yamlWrite(data));
say("name: Echo".yamlParse()["name"]);
```

**See also:** [`yamlParseOr`](#yamlParseOr), [`yamlWrite`](#yamlWrite)
