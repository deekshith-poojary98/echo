# Echo docs

Markdown under this tree is the **authoritative** source. The published site is plain HTML (no VitePress).

## Layout

| Area | Role |
| --- | --- |
| `language-semantics.md`, `module-semantics.md`, `failure-model.md` | Language contracts |
| `reference/` | Language index, operators, loops, CLI, inventories |
| `library/` | Prelude + `std/…` API reference |
| `errors-diagnostics/` | Error codes and limitations |
| `learn/`, `practice/`, `getting-started/` | Guides (secondary) |
| `classic/` | HTML theme, highlighter, playground |

## Build

```bash
python3 -m venv .venv-docs
source .venv-docs/bin/activate
pip install markdown
python tools/build_classic_docs.py --base /echo/
```

Output: `docs/_site/`.

Local preview without the `/echo/` prefix:

```bash
python tools/build_classic_docs.py --base / -o /tmp/echo-docs
cd /tmp/echo-docs && python3 -m http.server 8080
```

After adding a builtin or std export:

```bash
python tools/sync_builtins.py
```
