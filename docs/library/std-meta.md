# std/meta

Install-tree probe module. Proves `std/…` resolution; not a peel of a prelude family.

Import with `import name from "std/meta";`. Module rules: [Module semantics](/module-semantics).

## Exports

### `stdOk`

**Signature:** `stdOk() -> bool`

**Forms:** standalone (imported)

**Parameters:** none

**Returns:** `true`

**Aborts:** never

**Notes:** Constant-success probe used in examples and smoke tests.

**Example:**

```echo
import stdOk from "std/meta";
say(stdOk());
```

---

### `stdName`

**Signature:** `stdName` (exported `str` binding)

**Forms:** imported value

**Parameters:** n/a

**Returns:** the string `"echo-std"`

**Aborts:** never

**Notes:** Module identity string for the install-tree std package.

**Example:**

```echo
import stdName from "std/meta";
say(stdName);
```

## See also

- [Std inventory](/reference/std-inventory)
- [Library index](/library/index)
