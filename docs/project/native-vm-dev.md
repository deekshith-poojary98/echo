# Building and testing the native VM

The Rust bytecode VM lives in `crates/echo-vm` and is optional. Spec: [bytecode-vm](/project/bytecode-vm).

## Requirements

- Rust toolchain (rustc / cargo)
- Python 3.10+ with venv
- `maturin` (`pip install maturin` or `echolang[dev]`)

## Develop install

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
maturin develop -m crates/echo-vm/Cargo.toml --features python --release
elang --runtime native path/to/file.echo
```

Without the extension, `--runtime native` exits with **E3900**.

## Testing (required after VM changes)

Always rebuild the extension before pytest so Rust and Python stay matched:

```bash
maturin develop -m crates/echo-vm/Cargo.toml --features python --release
pytest tests/runtime/test_native_conformance.py tests/runtime/test_native_vm.py -q
```

- `test_native_conformance.py` — **python ↔ native parity** for the supported subset (parametrized cases). This is the gate for subset changes.
- `test_native_vm.py` — fast smoke (fib + loop).

Run only native-marked tests:

```bash
pytest -m native -q
```

Without `echo_vm` installed, native tests **skip** (do not fail the rest of the suite).

## Benches

```bash
PYTHONPATH=src python tools/bench_vs_python.py
```

Compares Echo python / Echo native / CPython on `fib(30)` and a tight loop.

## Standalone binary

```bash
cargo build -p echo-vm --release --bin echo-vm
# compile a chunk from Python, then run the .bc file with echo-vm
```
