# std/http

HTTP client helpers. Host-denied where the host disallows HTTP.

Import with `import name from "std/http";`. Module resolution rules: [Module semantics](/module-semantics).

Behavioral detail for each export lives with the prelude member (same implementation for peeled families).

## Exports

| Export | Reference |
| --- | --- |
| `httpGet` | [`httpGet`](/library/net#httpGet) |
| `httpPost` | [`httpPost`](/library/net#httpPost) |
| `httpGetOr` | [`httpGetOr`](/library/net#httpGetOr) |
| `httpPostOr` | [`httpPostOr`](/library/net#httpPostOr) |
| `httpOk` | [`httpOk`](/library/net#httpOk) |
| `httpRedirect` | [`httpRedirect`](/library/net#httpRedirect) |

## Example

```echo
import httpGet from "std/http";

// see linked member docs for httpGet
```

## See also

- [Std inventory](/reference/std-inventory)
- [Library index](/library/index)
