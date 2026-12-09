# Profile notes (X6)

Harness: `PYTHONPATH=src python tools/profile_echo.py`

## Summary (local run)

| Bench | Wall (approx) | Dominant cost |
| --- | --- | --- |
| `fib(22)` | ~1.4s | Recursive `evaluate` / `_call_user_function` / `isinstance` |
| `list_loop` (5k push) | ~0.11s | Statement loop + builtin dispatch |
| `method_calls` (2k `.length()`) | ~0.05s | `evaluate` + assign + `isinstance` |

## Findings

- Tree-walker dispatch (`Interpreter.evaluate` / `execute_statement`) and Python `isinstance` checks dominate cumulative time, not `Environment.get` parent walks.
- Variable-slot maps or method-name caches would not clearly move fib or these loops without broader interpreter specialization.
- **Decision for this pass:** ship the harness + these notes; defer slot/cache work until a hotspot is shown where lookup/dispatch (not recursion/`isinstance`) leads.

## Next (later)

- Profile with a method-heavy class microbench before adding an inline cache.
- Consider reducing isinstance chains in `evaluate` (dispatch table) before a bytecode VM (L3).
