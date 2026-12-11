# echo-vm

Optional Rust bytecode VM for [echolang](https://pypi.org/project/echolang/). Install alongside Echo:

```bash
pip install echolang echo-vm
# or: pip install "echolang[native]"
elang path/to/file.echo          # --runtime auto (default) uses native when available
elang --runtime python file.echo # force tree-walker
elang --runtime native file.echo # strict native (E3900/E3901 if unsupported)
```

Develop from a clone:

```bash
maturin develop -m crates/echo-vm/Cargo.toml --features python --release
```
