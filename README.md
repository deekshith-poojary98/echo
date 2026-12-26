# Echo

[![Test](https://github.com/deekshith-poojary98/echo/actions/workflows/test.yml/badge.svg)](https://github.com/deekshith-poojary98/echo/actions/workflows/test.yml)
[![Lint](https://github.com/deekshith-poojary98/echo/actions/workflows/lint.yml/badge.svg)](https://github.com/deekshith-poojary98/echo/actions/workflows/lint.yml)
[![Docs](https://github.com/deekshith-poojary98/echo/actions/workflows/deploy-docs.yml/badge.svg)](https://deekshith-poojary98.github.io/echo/)
[![PyPI](https://img.shields.io/pypi/v/echolang)](https://pypi.org/project/echolang/)
[![echo-vm](https://img.shields.io/pypi/v/echo-vm?label=echo-vm)](https://pypi.org/project/echo-vm/)
[![Python](https://img.shields.io/pypi/pyversions/echolang)](https://pypi.org/project/echolang/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Echo is a small scripting language for programs that should stay easy to read. Values have types, mistakes stop the program with a located error, and the command you run is `elang`.

Try it in the [browser playground](https://deekshith-poojary98.github.io/echo/playground.html), or read the [documentation](https://deekshith-poojary98.github.io/echo/).

## A first look

```echo
say("Hello, Echo!")

name: str = "Ada"
scores: list = [8, 13, 21]

fn total(values: list) -> int {
    sum: int = 0
    foreach value: int in values {
        sum = sum + value
    }
    return sum
}

say("${name} scored ${total(scores)}")
```

```text
Hello, Echo!
Ada scored 42
```

A trailing `;` is optional when a newline ends the statement, unless the next line starts with `[` or `(`.

## Features

- Typed declarations, parameters, and returns, with checks when values are bound
- Lists, hashes, string interpolation, and method calls
- Functions as values, unions such as `int | str`, and type aliases
- File modules with `import` and `export`, including `std/…` libraries
- Classes with fields, methods, and interfaces
- A command line with a REPL, checker, formatter, linter, test runner, and language server
- An optional native runtime that runs single-file programs on a Rust bytecode VM

Echo has no class inheritance, generics, `try` / `catch`, or package registry. Failures abort with an error. Recovery uses inquiry helpers and `*Or` functions. See [known limitations](https://deekshith-poojary98.github.io/echo/errors-diagnostics/known-limitations.html) and the [failure model](https://deekshith-poojary98.github.io/echo/failure-model.html).

## Install

Echo needs Python 3.10 or newer. The PyPI package is `echolang`. The command is `elang`, because many shells already use `echo`.

```bash
python3 -m pip install --user pipx
python3 -m pipx ensurepath
pipx install echolang
elang --version
```

Open a new terminal after `ensurepath` if `elang` is not found.

To install the native runtime as well:

```bash
pipx install "echolang[native]"
```

`echo-vm` wheels are built for CPython 3.10–3.14 on Linux x86_64 (manylinux), Windows x64, and macOS (universal2: Apple silicon and Intel). On other platforms pip builds `echo-vm` from source, which needs a Rust toolchain. `echo-vm` must be the release made with your `echolang`: when it is missing or too old, `elang` runs programs on the Python runtime instead.

You can also install from GitHub:

```bash
pipx install git+https://github.com/deekshith-poojary98/echo.git
```

From a clone:

```bash
pip install -e ".[dev]"
elang --version
```

Build the native extension from a clone with:

```bash
pip install -e ".[dev]"
maturin develop -m crates/echo-vm/Cargo.toml --features python --release
```

## Run a program

Save this as `hello.echo`:

```echo
say("Hello, Echo!")
```

```bash
elang hello.echo
```

```text
Hello, Echo!
```

Other commands:

```bash
elang                  # REPL
elang check hello.echo
elang fmt hello.echo
elang test .
elang --runtime python hello.echo
elang --runtime native hello.echo
```

`--runtime auto` is the default. It uses the native VM when `echo_vm` is installed, and the Python runtime otherwise.

## Documentation

- [Install Echo](https://deekshith-poojary98.github.io/echo/getting-started/installation.html)
- [First program](https://deekshith-poojary98.github.io/echo/learn/first-program.html)
- [Language reference](https://deekshith-poojary98.github.io/echo/)
- [Rosetta Code](https://rosettacode.org/wiki/Category:Echo)
- [Examples](examples/)

## Development

```bash
pip install -e ".[dev]"
pytest
```

Native tests need the extension built as shown above, then:

```bash
pytest -m native
python tools/native_release_gate.py
```

Source lives in `src/echo/`. The native VM is in `crates/echo-vm/`. Sample programs are in `examples/`.

## License

Echo is available under the [MIT License](LICENSE). Issues and pull requests are welcome.
