# Library index

Echo’s callable surface: prelude builtins and `std/…` modules.

## How entries are written

Each member uses a fixed reference shape:

- **Signature** — call form(s)
- **Forms** — standalone and/or method
- **Parameters** / **Returns** / **Aborts**
- **Notes** — normative detail
- **Example** — minimal program

Inventories list every name that exists; these pages describe behavior.

Shared kwargs / mutation / callback rules: [Library conventions](/library/conventions).

## Prelude (by topic)

| Topic | Page |
| --- | --- |
| I/O | [I/O](/library/io) |
| Conversion | [Conversion](/library/conversion) |
| Strings | [Strings](/library/string) |
| Numbers | [Numbers](/library/math) |
| Lists | [Lists](/library/list) |
| Hashes | [Hashes](/library/hash) |
| Files and OS | [Files and OS](/library/fs-os) |
| HTTP, URL, Base64 | [HTTP and URL](/library/net) |
| Time | [Time](/library/time) |
| JSON and YAML | [JSON and YAML](/library/data) |
| Regex | [Regex](/library/re) |
| Testing | [Testing](/library/testing) |
| Conventions | [Library conventions](/library/conventions) |

Full name list: [Builtin inventory](/reference/builtin-inventory).

## `std/…` modules

Install-tree modules re-export (or thin-wrap) the same families. Prefer `import … from "std/…"` for new code; prelude names remain for a compatibility window.

| Module | Page |
| --- | --- |
| `std/base64` | [std/base64](/library/std-base64) |
| `std/fs` | [std/fs](/library/std-fs) |
| `std/http` | [std/http](/library/std-http) |
| `std/json` | [std/json](/library/std-json) |
| `std/math` | [std/math](/library/std-math) |
| `std/meta` | [std/meta](/library/std-meta) |
| `std/os` | [std/os](/library/std-os) |
| `std/random` | [std/random](/library/std-random) |
| `std/re` | [std/re](/library/std-re) |
| `std/time` | [std/time](/library/std-time) |
| `std/url` | [std/url](/library/std-url) |
| `std/yaml` | [std/yaml](/library/std-yaml) |

Module rules: [Module semantics](/module-semantics). Export list: [Std inventory](/reference/std-inventory).
