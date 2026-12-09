# std/os

Process and environment helpers. `run` is host-gated.

Import with `import name from "std/os";`. Module resolution rules: [Module semantics](/module-semantics).

Behavioral detail for each export lives with the prelude member (same implementation for peeled families).

## Exports

| Export | Reference |
| --- | --- |
| `env` | [`env`](/library/fs-os#env) |
| `envOr` | [`envOr`](/library/fs-os#envOr) |
| `args` | [`args`](/library/fs-os#args) |
| `run` | [`run`](/library/fs-os#run) |

## Example

```echo
import env from "std/os";

// see linked member docs for env
```

## See also

- [Std inventory](/reference/std-inventory)
- [Library index](/library/index)
