# Echo bytecode VM

Status: **drafted (3.0.x)**. The Python AST tree-walker remains the default runtime until native parity is green. Opt in with `elang --runtime native`.

## Goal

Execute Echo on a **Rust stack machine** from a **versioned bytecode chunk**, so hot loops and recursion can beat CPython. Frontend (lexer / parser / analyzer) stays in Python for now; the compiler lowers an analyzed AST to a chunk.

## Pipeline

```text
Source → Lexer → Parser → Analyzer → Bytecode compiler → Chunk → Rust VM
                                         ↘ (fallback) Python Interpreter
```

## Chunk format (v1)

Binary, little-endian.

| Field | Type | Notes |
| --- | --- | --- |
| magic | `[u8;4]` | `ECHO` |
| version | `u16` | `1` |
| flags | `u16` | reserved `0` |
| const_count | `u32` | |
| consts | … | see const encoding |
| func_count | `u32` | |
| funcs | … | name, arity, local_count, code_offset, code_len, line_offset |
| code_len | `u32` | |
| code | `[u8; code_len]` | opcode stream |
| line_len | `u32` | |
| lines | `[u32; line_len]` | Echo 1-based source line per bytecode index (or sparse map: pairs) |

### Const encoding

Each const: `tag: u8` then payload.

| Tag | Meaning | Payload |
| --- | --- | --- |
| 0 | null | — |
| 1 | bool | `u8` (0/1) |
| 2 | i64 | `i64` |
| 3 | f64 | `f64` |
| 4 | string | `u32` len + UTF-8 bytes |
| 5 | bigint | `u32` len + decimal ASCII (fallback path) |
| 6 | function ref | `u32` function index |

### Calling convention

- Arguments pushed left-to-right; `CALL arity` pops arity args + callee.
- Callee is a function const or local holding a function.
- Frame: `locals[0..arity)` = args; extra locals zeroed to null.
- `RETURN` pops one value (or pushes null if void) and restores caller.

## Opcodes (v1)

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
| `ABORT` | `0x7F` | msg → (abort) |

Relative jumps are from the address **after** the instruction.

## Value model

Rust tagged values:

- Immediate: `null`, `bool`, `i64`, `f64`
- Heap: `BigInt`, `Str`, `List`, `Hash`, `Function`, `Builtin`, `Instance` (phase 2+)

Integer arithmetic stays on `i64` until overflow, then promotes to `BigInt` (Echo `int` is unbounded).

Truthiness matches Echo: falsy = `false`, `null`, `0`, `0.0`, `""`, `[]`, `{}`.

## Abort model

VM aborts map to Echo runtime failures:

- Type/op errors → coded messages (subset of E2xxx / E1xxx as implemented)
- `ABORT` opcode / builtin `fail` → message + exit 1
- Stack overflow (frame depth) → `E2797`-compatible message

Host I/O (`say`, files, HTTP) goes through a `Host` trait in Rust; policy mirrors Python `Host` flags when wired.

## Unsupported constructs

Native runtime **must** reject unsupported AST with a clear error (`not supported on native runtime: …`), never silently wrong results. Expand surface by conformance against the Python walker (`tests/runtime/test_native_conformance.py`, marker `native`).

## Series

| Slice | Scope |
| --- | --- |
| 3.0.0 | Spec + benches + Level-1 VM (`--runtime native`) |
| 3.0.x | Lists/hashes/strings/builtins/modules/classes |
| 3.1 | Default to native when parity green; maturin wheels; optional WASM |

## Bench status (local)

Harness: `tools/bench_vs_python.py`.

- Recursive `fib(30)`: native **beats** in-process CPython (~0.7× wall after `CALL_KNOWN` + local-IP loop).
- Tight `for` sum (~1e7): native **beats** in-process CPython (~0.5×).
- Both crush the Python tree-walker by large factors.

Default `elang` remains `--runtime python` until full-language parity (modules/classes/builtins still growing).
