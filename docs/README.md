# Echo docs

Markdown under this tree is the **authoritative** source for Echo's surface. When implementation and this manual disagree, change the manual only after an explicit language decision — see `language-semantics.md`.

The published site is plain static HTML (no VitePress), built by `tools/build_classic_docs.py`. Internal planning notes (`project/priority.md`, `project/profile-notes-x6.md`, `project/think-aloud-lessons-1-4.md`), historical archives (`archive/`), and this `README.md` stay in the repository for contributors and are excluded from the published site.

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

## Testing code examples and links

`pytest tests/test_docs_examples.py` verifies every published `echo` code block and checks every internal link and `#anchor` in the generated HTML:

- Plain ```` ```echo ```` blocks are executed and must exit `0` (paired `Output` ```` ```text ```` blocks are compared against stdout).
- ```` ```echo error=E1004 ```` marks a deliberate error example, verifies the exact `EchoError.code`, and renders a badge without a **Run** button.
- ```` ```echo check ```` runs lexer, parser, and static semantic analysis without executing host I/O or interactive `ask()`/`readLine()` calls.
- ```` ```echo file=math.echo ```` writes a named module file inside the current `##` section's temporary directory so multi-file examples run together.
- ```` ```echo skip ```` skips execution for syntax templates or non-terminating loops (`while true`).

