# Echo

[![Test](https://github.com/deekshith-poojary98/echo/actions/workflows/test.yml/badge.svg)](https://github.com/deekshith-poojary98/echo/actions/workflows/test.yml)
[![Lint](https://github.com/deekshith-poojary98/echo/actions/workflows/lint.yml/badge.svg)](https://github.com/deekshith-poojary98/echo/actions/workflows/lint.yml)
[![Docs](https://github.com/deekshith-poojary98/echo/actions/workflows/deploy-docs.yml/badge.svg)](https://deekshith-poojary98.github.io/echo/)
[![PyPI](https://img.shields.io/pypi/v/echolang)](https://pypi.org/project/echolang/)
[![Python](https://img.shields.io/pypi/pyversions/echolang)](https://pypi.org/project/echolang/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Echo is a small interpreted scripting language. Types are declared explicitly and checked at runtime. Abort is the default failure mode; recovery is inquiry and `*Or` twins, not `try` / `catch`.

Docs: [https://deekshith-poojary98.github.io/echo/](https://deekshith-poojary98.github.io/echo/) (plain HTML) — includes a [browser playground](https://deekshith-poojary98.github.io/echo/playground.html).

```echo
import add from "lib/math";
import stdOk from "std/meta";

say("2+3 =", add(2, 3));
say("std ready:", stdOk());
```

**2.0** is path resolution + std modules — nested / relative imports and `import … from "std/…"`. It is **not** a package manager (no registry, lockfiles, or `elang add`).

**2.1** is YAML + a thin LSP stub + std maturity on that surface — `std/yaml`, `elang lsp` / editor client, abort `Stack:` / `trace`, further peels (`std/math`, `std/random`, …), `elang std`, and generated inventories. Still not a package registry or full IDE language server.

## What you get

- Typed declarations and parameters; runtime checks on bind / assign / return
- `list` and `hash`, string interpolation, method calls, `use mut`, lexical scope
- File modules: `export` / `import name from "module"` (sibling, `./…`, `../…`, nested `"lib/math"`, reserved `"std/…"`)
- Type aliases, object types (`exact { ... }` too), unions (`int | str`), first-class functions and builtins-as-values
- Nominal `class` with `new { ... }` fields, methods (`this`), type methods, unbound methods, and `interface` (optional `implements`; no inheritance)
- Thin scripting stdlib via `std/…` (`std/fs`, `std/json`, `std/os`, `std/re`, `std/time`, `std/http`, `std/url`, `std/base64`, `std/yaml`, `std/math`, `std/random`); core prelude stays small by default (`--full-prelude` restores peeled names); host-gated where noted
- CLI: run a file, REPL, `check`, `test`, `fmt`, `lint`, `builtins`, `std`, `lsp`, `new`, optional `--level 1..4`
- Editor: VS Code / Cursor extension with TextMate highlighting, tasks, and `elang lsp` (hover, goto-def, diagnostics)

## What you do not

- No class inheritance (`extends`), no generics, no `try` / `catch`, no package registry
- Type inference is limited — you still declare types
- See [Known Limitations](https://deekshith-poojary98.github.io/echo/errors-diagnostics/known-limitations.html) and [failure model](https://deekshith-poojary98.github.io/echo/failure-model.html)

## Install

Python 3.10+. Prefer the command name **`elang`** — short, and shells often reserve `echo`. The package also registers `echolang` (and `echo`).

Package name on PyPI is **`echolang`**.

### pipx (recommended)

```bash
python3 -m pip install --user pipx
python3 -m pipx ensurepath
pipx install echolang
elang --version
elang builtins --count
elang std
elang std --exports
```

From GitHub instead of PyPI:

```bash
pipx install git+https://github.com/deekshith-poojary98/echo.git
```

### From a clone

```bash
pip install .
# or: pip install -e .
elang path/to/file.echo
```

### Native runtime (3.0)

CLI file runs default to **`--runtime auto`**: single-file programs use the Rust VM when `echo_vm` is installed; import graphs and native gaps fall back to the Python walker.

```bash
pip install "echolang[native]"   # succeeds without the unpublished echo-vm package
# then install the extension from a clone or a built wheel:
# from a clone:
pip install -e ".[dev]"
maturin develop -m crates/echo-vm/Cargo.toml --features python --release
elang path/to/file.echo                 # auto
elang --runtime python path/to/file.echo
elang --runtime native path/to/file.echo  # strict
```

See [docs/project/native-vm-dev.md](docs/project/native-vm-dev.md).

## Layout

- `src/echo/` — frontend, semantics, modules, runtime, CLI
- `src/echo/std/` — install-tree modules for `import … from "std/…"`
- `docs/` — authoritative manual (markdown); classic HTML site via `tools/build_classic_docs.py`
- `docs/language-semantics.md` — language contract (v0.2 base; additive through **2.1.x**)
- `docs/module-semantics.md` — v0.3 module contract (+ **2.0** / **2.1** path / std notes)
- `docs/reference/builtin-inventory.md` — generated prelude list
- `docs/reference/std-inventory.md` — generated `std/…` modules + exports (`python tools/sync_builtins.py`)
- `examples/` — sample programs (`std_imports.echo`, `yaml_and_math.echo`, `modules_demo/`, …)

## License / contributing

Licensed under the [MIT License](LICENSE). Issues and pull requests are welcome.
