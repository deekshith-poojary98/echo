# Echo bytecode VM

Status: **3.2.0**. CLI default is `--runtime auto` (native for single-file when `echo_vm` is installed; import graphs and unsupported AST fall back to python). Strict: `--runtime native`. Force walker: `--runtime python`.

## Goal

Execute Echo on a **Rust stack machine** from a **versioned bytecode chunk**, so hot loops and recursion can beat CPython. Frontend (lexer / parser / analyzer) stays in Python for now; the compiler lowers an analyzed AST to a chunk.

## Pipeline

```text
Source(s) → ModuleLoader → Analyzer → per-module compile → linker → Chunk → Rust VM
                                                      ↘ HOST_CALL → Python Host/builtins
                                                      ↘ (default) Python Interpreter
```

## Chunk format (v2)

Binary, little-endian. The compiler writes v4; the VM also reads v1–v3 chunks. `echo_vm.CHUNK_VERSIONS` lists the versions an installed VM accepts, and `echolang` falls back to the Python runtime (**E3900** under `--runtime native`) when its version is missing.

| Field | Type | Notes |
| --- | --- | --- |
| magic | `[u8;4]` | `ECHO` |
| version | `u16` | `2` |
| flags | `u16` | reserved `0` |
| const_count | `u32` | |
| consts | … | see const encoding |
| func_count | `u32` | |
| funcs | … | name, arity `u16`, local_count `u16`, code_offset `u32`, code_len `u32`, flags `u32`, then (v2) `u32` param count + param name strings |
| class_count | `u32` | |
| classes | … | name, field_count, field name strings (declaration order) |
| code_len | `u32` | |
| code | `[u8; code_len]` | opcode stream |
| line_len | `u32` | |
| lines | `[u32; line_len]` | Echo 1-based source line per bytecode byte (`0` = the caller's call site) |
| column_len | `u32` | v2 only |
| columns | `[u32; column_len]` | 1-based source column per bytecode byte |

Function flags: bit 31 marks the extended form. Bits 0–15 hold the required argument count, bit 16 marks a variadic last parameter (extra arguments are packed into a list), and bit 17 means local slot `arity` receives the number of arguments the caller supplied (the prologue fills defaults from it).

### Const encoding

Each const: `tag: u8` then payload.

| Tag | Meaning | Payload |
| --- | --- | --- |
| 0 | null | — |
| 1 | bool | `u8` (0/1) |
| 2 | i64 | `i64` |
| 3 | f64 | `f64` |
| 4 | string | `u32` len + UTF-8 bytes |
| 5 | bigint | `u32` len + decimal ASCII |
| 6 | function ref | `u32` function index |

### Calling convention

- Arguments pushed left-to-right; `CALL arity` pops arity args + callee.
- Callee is a function const or local holding a function.
- Frame: `locals[0..arity)` = args; extra locals zeroed to null.
- Too many or too few arguments abort with **E2202** / **E2205**. Missing defaulted parameters start as null; the function prologue evaluates their defaults, checks parameter types (**E2706**) and unpacks destructured parameters.
- `RETURN` pops one value (or pushes null if void) and restores caller.

## Opcodes (v2)

| Op | Encoding | Stack effect |
| --- | --- | --- |
| `NOP` | `0x00` | |
| `LOAD_CONST` | `0x01` + `u32` idx | → const |
| `LOAD_LOCAL` | `0x02` + `u16` slot | → local |
| `STORE_LOCAL` | `0x03` + `u16` slot | value → |
| `POP` | `0x04` | x → |
| `DUP` | `0x05` | x → x x |
| `ADD` `SUB` `MUL` `DIV` `MOD` | `0x10`–`0x14` | a b → r |
| `NEG` | `0x15` | a → r |
| `NOT` | `0x16` | a → r |
| `EQ` `NE` `LT` `LE` `GT` `GE` | `0x20`–`0x25` | a b → bool |
| `JUMP` | `0x30` + `i32` rel | |
| `JUMP_IF_FALSE` | `0x31` + `i32` rel | cond → |
| `JUMP_IF_TRUE` | `0x32` + `i32` rel | cond → |
| `CALL` | `0x40` + `u16` arity | …args callee → ret |
| `RETURN` | `0x41` | value → (to caller) |
| `CALL_KNOWN` | `0x42` + `u16` arity + `u32` func | …args → ret (no callee push) |
| `SAY` | `0x50` + `u16` arity | …args → null |
| `MAKE_LIST` | `0x60` + `u16` n | …elems → list |
| `MAKE_HASH` | `0x61` + `u16` n | …k v → hash |
| `INDEX_GET` | `0x62` | obj idx → val |
| `INDEX_SET` | `0x63` | obj idx val → val |
| `LEN` | `0x64` | obj → int |
| `TO_STR` | `0x65` | value → string |
| `GET_GLOBAL` | `0x70` + `u32` name const | → val |
| `SET_GLOBAL` | `0x71` + `u32` name const | val → |
| `LOAD_BUILTIN` | `0x72` + `u32` name const | → builtin fn |
| `HOST_CALL` | `0x73` + `u16` arity + `u32` name const | …args → ret |
| `NEW` | `0x80` + `u32` class_id | …field values → instance |
| `GET_FIELD` | `0x81` + `u32` name const | instance → field |
| `SET_FIELD` | `0x82` + `u32` name const | instance value → instance |
| `CHECK_TYPE` | `0x83` + `u8` mask + `u32` class const + `u32` message const | value → value (aborts on mismatch) |
| `CHECK_LEN` | `0x84` + `u16` n + `u8` at_least | list → list (**E3206** / **E3205**) |
| `GET_KEY` | `0x85` + `u32` key const | hash-or-instance → value (**E2711** / **E3207**) |
| `CHECK_LOCAL` | `0x86` + `u16` slot + `CHECK_TYPE` operands | (checks a local) |
| `FREEZE` | `0x87` | list/hash/instance → (frozen, peek) |
| `ITER_SNAPSHOT` | `0x88` | list/hash → list copy |
| `CALL_METHOD` | `0x89` + `u16` argc + `u32` name const | receiver …args → ret (`Class::method` or builtin) |
| `ABORT` | `0x7F` | msg → (abort) |

Type masks: int 1, float 2, str 4, bool 8, list 16, hash 32, fn 64, null 128. The class const is `0xFFFFFFFF` when no class is allowed. The first `{}` in the message is replaced by the value's Echo type name.

Messages produced by the VM may start with `[Exxxx] `; the VM reports that code with the error.

Relative jumps are from the address **after** the instruction.

## Value model

Rust tagged values:

- Immediate: `null`, `bool`, `i64`, `f64`
- Heap: `Str`, `List`, `Hash`, `Function`, `Builtin` / `HostBuiltin`, `Instance`

Integer arithmetic stays on `i64` until it overflows, then continues on arbitrary-precision integers, like the Python runtime.

Truthiness matches Echo: falsy = `false`, `null`, `0`, `0.0`, `""`, `[]`, `{}`.

## Abort model

VM aborts map to Echo runtime failures:

- Type/op errors → coded messages (subset of E2xxx / E1xxx as implemented)
- `ABORT` opcode / builtin `fail` → message + exit 1
- Stack overflow (frame depth) → `E2797`-compatible message

Prelude / Host builtins: core set in Rust (`say`, `length`, `type`, coercions, list/hash helpers, …); remaining names trampoline via `HOST_CALL` into Python `Host` / `Interpreter._invoke_builtin_values` (same policy as the tree-walker).

## Supported native surface (3.0.0)

| Area | Native |
| --- | --- |
| Arithmetic / compare / `&&` `\|\|` `!` | yes |
| Locals, assign, compound assign, `a[i] +=` | yes |
| `if` / `while` / `for` / `foreach`, `break` / `continue` | yes |
| `fn` / `return`, `if` expr | yes |
| Lists / hashes / index / `.length` | yes |
| String concat + `${}` interpolation | yes |
| Modules `import` / `export` (local + `std/…`) | yes (linked chunk) |
| Classes: fields, `this` methods, type methods, construction | yes |
| Prelude / Host builtins | yes (Rust core + Python trampoline) |
| `fail` | yes (host builtin, **E2825**) |
| Named arguments, defaults, variadic and destructured parameters | yes |
| Destructuring declarations (`[a, b] = …`, `{ name } = …`) | yes (hash rest binding falls back) |
| Declared types checked at runtime (variables, fields, parameters) | yes |
| Echo functions as callbacks to host builtins (`map`, `filter`, …) | yes |
| Positional construction `P(3, 4)` | yes |
| `switch` (literal + type arms) | yes |
| `echo-vm` wheels / `echolang[native]` | yes (CI builds; publish on tag) |

## Unsupported (E3901 — must not silently run)

Under `--runtime auto`, these fall back to the Python walker. Under `--runtime native`, they abort with **E3901**:

- `interface` / `implements` / `priv`
- Lambdas
- Bound method values (`p.length` without a call) and builtin method values (`xs.length`)
- Range values, slices, multi-index assignment
- `switch` destructuring arms (list/hash patterns)
- Class inheritance (language-held)

Never produce wrong results for rejected AST. Conformance: `pytest -m native` and `python tools/native_release_gate.py`.

## Held beyond 3.0.0

- WASM target
- Native REPL
- JIT

## Bench status (local)

Harness: `tools/bench_vs_python.py`.

- Recursive `fib(30)`: native **beats** in-process CPython (~0.7× wall after `CALL_KNOWN` + local-IP loop).
- Tight `for` sum (~1e7): native **beats** in-process CPython (~0.5×).
