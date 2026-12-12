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
elang path/to/file.echo                 # --runtime auto (default)
elang --runtime native path/to/file.echo
elang --runtime python path/to/file.echo
```

Without the extension, `--runtime auto` uses python; `--runtime native` exits with **E3900**. Under `auto`, multi-file `import` graphs also use python (linker parity still growing); pass `--runtime native` to force the linked VM path.

PyPI: install wheels with `pip install echo-vm` or `pip install "echolang[native]"`. CI builds the wheels in `.github/workflows/wheels.yml`.

## Testing (required after VM changes)

Always rebuild the extension before pytest so Rust and Python stay matched. After `maturin develop`, re-run `pip install -e ".[dev]"` if `elang` loses the `echo` package (maturin can replace the editable install).

```bash
maturin develop -m crates/echo-vm/Cargo.toml --features python --release
pip install -e ".[dev]"
pytest -m native -q
python tools/native_release_gate.py
```

- `test_native_conformance.py` — **python ↔ native parity** (control, builtins, classes, …)
- `test_native_modules.py` — modules_demo under native
- `test_native_vm.py` — fib + loop smoke
- `tools/native_release_gate.py` — pytest `-m native` plus a fixed example list

Without `echo_vm` installed, native tests **skip** (do not fail the rest of the suite).

Supported vs **E3901** leftovers: [bytecode-vm](/project/bytecode-vm#supported-native-surface-300).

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
