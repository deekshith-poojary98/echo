# std/time

Clock, duration, and formatting helpers.

Import with `import name from "std/time";`. Module resolution rules: [Module semantics](/module-semantics).

Behavioral detail for each export lives with the prelude member (same implementation for peeled families).

## Exports

| Export | Reference |
| --- | --- |
| `now` | [`now`](/library/time#now) |
| `wait` | [`wait`](/library/io#wait) |
| `formatTime` | [`formatTime`](/library/time#formatTime) |
| `parseTime` | [`parseTime`](/library/time#parseTime) |
| `days` | [`days`](/library/time#days) |
| `hours` | [`hours`](/library/time#hours) |
| `minutes` | [`minutes`](/library/time#minutes) |

## Example

```echo
import now from "std/time";

// see linked member docs for now
```

## See also

- [Std inventory](/reference/std-inventory)
- [Library index](/library/index)
