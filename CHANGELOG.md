# Changelog

## Unreleased

HTTP:

- `httpGet` / `httpPost` reject CR, LF, NUL, other C0 controls, and spaces in the URL (same injection surface as request headers). `InvalidURL` is mapped to **E2852** instead of leaking a Python traceback.

Types:

- Index assignment, index `+=`, and mutating builtins (`ensure`, …) re-check object/exact bindings, so `p["age"] = "old"` and extra fields on `exact { … }` abort instead of silently corrupting the hash.

Native VM:

- Class methods on unknown receivers (`dynamic`, list elements, constructions) dispatch through `CALL_METHOD` instead of being compiled as `length`/`push` builtins.
- Runtime `fn(...)` checks require a matching function identity (or compatible builtin), not merely `TYPE_FN`.
- Linked module graphs initialize each module once in topological order (diamond imports no longer re-run shared inits).
- The compiler writes bytecode chunk **v4** (new `CALL_METHOD` opcode). `echolang` and `echo-vm` must be released together; with an older `echo-vm`, `--runtime auto` uses the Python runtime and `--runtime native` reports **E3900**.

## 3.2.0 - 2026-12-20

Fixes for the open QA-audit issues #123–#142.

**Breaking changes**

- The `echo` console script is no longer installed (#140). It shadowed `/bin/echo` for `env echo`, `xargs echo`, `run("echo", …)` and similar callers. Use `elang` or `echolang`. `--help` output now names `elang`.
- Unknown string escapes are lex errors (**E0002**) instead of silently dropping the backslash (#141). The supported escapes are `\\`, `\"`, `\'`, `\n`, `\t`, `\r` and `\$`.
- Commas are required between call arguments, list elements, hash pairs, parameters, class-construction fields and patterns (#124). A trailing comma is still allowed.
- Builtins reject extra arguments with **E2604** (`push() expected at most 1 argument(s), got 2`) instead of ignoring them (#126).
- Float `%` truncates toward zero like int `%` (`-7.0 % 2.0` is `-1.0`), on both runtimes (#130).
- Module specifiers are case-sensitive on every filesystem; `import x from "DATA"` for `data.echo` is **E3002** (#137).
- `rangeList`, `rangeListInclusive` and range values are limited to 10,000,000 elements (#133).

Release note: the compiler now writes bytecode chunk **v3** (new `FREEZE` and `ITER_SNAPSHOT` opcodes). `echolang` and `echo-vm` must be released together; with an older `echo-vm`, `--runtime auto` uses the Python runtime and `--runtime native` reports **E3900**.

Language and checker:

- A class construction such as `P {x: 1}` is accepted inside call arguments, binary operands, list/hash elements, interpolation and `if` conditions (#123).
- Standalone mutating builtins work: `push(xs, 1)`, `insertAt`, `pull`, `removeValue`, `order`, `merge`, `empty`, `ensure`, `take`, `take_last`, `wipe` (#125).
- The static index check (**E2715**) no longer rejects valid programs after destructuring assignment or mutation through an alias (#135).
- Assigning another member of a union inside a `type(x) == "…"` guard is accepted; narrowing then follows the assigned value (#136).
- `foreach` iterating a snapshot is documented and identical on both runtimes (#142).

Native VM:

- Values bound with `const` stay frozen through aliases, parameters and destructuring: in-place mutation aborts with **E3203** on both runtimes (#129).
- `foreach` walks a snapshot of the list or hash keys, so mutating the collection in the body cannot loop forever (#142).
- Floats print like the Python runtime (`1.5e+20`, `1e-07`) (#132).
- `+` on two lists, `i64::MIN` division and modulo, and float `%` match the Python runtime (#128, #130, #131).

Diagnostics:

- Runtime type errors name Echo types (`hash`, `null`, `fn`, `P`) instead of Python classes (#127).
- `base64Decode` reports invalid input and non-UTF-8 payloads in Echo wording with **E2854** on both runtimes (#134).
- `rangeList` over the limit is a located error; earlier output is flushed first (#133).

Language server:

- A malformed message, bad position or non-string text no longer ends `elang lsp`. Bad JSON gets `-32700`, bad parameters `-32602`, handler failures `-32603`; notifications are logged to stderr (#138).
- Positions are converted between UTF-16 code units (LSP) and code points (Echo), so hover, go-to-definition and diagnostics stay correct after emoji (#139).

Echo IDE:

- `ask()` / `readLine()` no longer hang the IDE on "Running…". Output streams into the OUTPUT pane as it is produced, and an input line sits under the output while a program runs (Enter sends a line, Ctrl+D ends input).
- Programs run in a separate process: **Run** becomes **Stop** (`Cmd/Ctrl+.`, `Shift+F5`) and ends infinite loops or programs waiting on input, the status shows a live timer, and saved files run with their own folder as the working directory.
- Modern look: Echo logo (the docs-site bars mark) and version badge in the toolbar, rounded buttons, a file tab with an unsaved dot, a pill status badge, and the Echo icon as the window icon.
- File explorer: **Open Folder…** (`Cmd/Ctrl+Shift+O`, or `elang ide <folder>`) adds a sidebar tree; click files to open them (with file-type icons and keyboard navigation), **+** creates a file, **↻** rescans, `Cmd/Ctrl+B` toggles it.
- The OUTPUT panel collapses to its header bar (▾ button, `Cmd/Ctrl+J`, or click the title) and reopens on Run or on a failing run. New Help menu: Keyboard Shortcuts (`F1`), Documentation, About.
- Failed runs highlight the error line in the editor (red gutter dot), and diagnostic `file:line:column` locations in the output are clickable.
- Editor: four-space indentation matching `elang fmt`, block indent/outdent (Tab / Shift+Tab), smart Backspace, `}` auto-outdent, Enter between braces, Toggle Comment (`Cmd/Ctrl+/`), Go to Line (`Cmd/Ctrl+L`), zoom (`Cmd/Ctrl+=`, `-`, `0`), Clear Output (`Cmd/Ctrl+K`), Edit/View menus and toolbar tooltips with shortcuts.

Documentation and site:

- Documented the `[` and `(` newline-continuation rule across README, language contract, guides, and troubleshooting, and added `;` hints to parser/analyzer diagnostics when a new line starts with `[` or `(` (#150).
- Fixed untyped destructuring example in `variables-and-types.md` (#151), aligned Lesson 1 with the browser playground (#158), and added an Echo IDE guide (`getting-started/ide.md`) (#155).
- Removed unused VitePress configuration and npm lockfiles, keeping `docs/classic/` as the single static HTML pipeline synced by `tools/sync_builtins.py` (#153).
- Reorganized sidebar navigation (`Start`, `Learn`, `Guides`, `Language`, `Library`, `Diagnostics`, `Project`), excluded internal notes and archive stubs from the published site, and added co-documented `#` anchors on library pages (#152, #161).
- Redesigned the classic docs experience with a new-user landing page, `404.html`, self-hosted variable fonts, client-side search (`/` or `Cmd`/`Ctrl+K`), mobile drawer navigation, collapsible sidebar sections, copy & **Run** buttons on code blocks, sticky right-hand table of contents, Previous/Next links, and a side-by-side playground with line numbers and `?code=` deep links (#159, #160, #161).
- Added CI verification (`tests/test_docs_examples.py`) for all published `echo` code blocks, expected error codes, and internal site links/anchors (#154).

## 3.1.1 - 2026-12-19

Fixes from the 3.1.0 QA audit (#96–#118). The native VM now runs the same programs as the Python runtime with the same output and diagnostics, or refuses them with **E3901** so `--runtime auto` falls back.

Release note: the compiler now writes bytecode chunk **v2**, so `echolang` and `echo-vm` must be released together. With an older `echo-vm`, `--runtime auto` uses the Python runtime and `--runtime native` reports **E3900**.

Native VM:

- Top-level variables read or written inside functions use the real value instead of a `<host NAME>` placeholder (#96).
- Named arguments bind by name (#97). Default parameter values apply (#98). Destructured parameters bind (#99). Variadic parameters collect their arguments into a list (#100).
- Echo functions can be passed to host builtins such as `map`, `filter` and `reduce` (#102).
- Declared types are checked at runtime for variables, assignments, class fields and parameters (**E2001**, **E2706**) (#104).
- Integers past 64 bits continue as arbitrary-precision integers instead of turning into floats or strings (#105).
- `p.length` and `xs.length` method values are no longer compiled to `len()`; `auto` runs them on the Python runtime (#106).
- Positional construction `P(3, 4)` works (#107). `type()` of a function is `fn` (#108).
- Errors raised by host builtins keep their own code and message (`fail` **E2825**, `assert` **E2819**, `asInt` **E2606**, …) (#109).
- VM errors use the same code, message, error label and column as the Python runtime; deep recursion reports the recursive call (#110).
- `trace()` reports the call column and the enclosing function (#111).
- Float division and modulo by zero abort with **E2102** / **E2103** (#118).
- List and hash destructuring declarations run natively.

Python runtime and checker:

- Instances list fields in declaration order when defaults are used (#112).
- A constant out-of-range string index is reported as **E2713** (#115).
- `x.default("guest")` works when `x` is `null` (#117).
- Error panels print source snippets such as `xs[i]` verbatim.

Packaging and docs:

- `echo-vm` builds with PyO3 0.30 and supports CPython 3.14 (#114).
- The wheel workflow builds CPython 3.10–3.14 wheels for Linux x86_64, Windows x64 and macOS universal2, smoke-tests them without Rust, and collects them into one `echo-vm-dist` artifact (#113).
- README and the CLI reference list the `echo-vm` platform and Python matrix (#113, #114).
- The CLI reference documents that a normal run performs the static checks before the first line executes (#116).

## 3.1.0

Packaging release for the native VM, plus the audit fixes that followed 3.0.0.

- `echo-vm` 3.1.0 is published with `echolang` 3.1.0.
- `pip install "echolang[native]"` installs `echo-vm==3.1.0`.
- Native runtime errors use the Python error codes and include file, line, column, and caret.
- `elang check` reports statically decidable type errors, unknown methods, unknown class fields, constant division by zero, and constant out-of-range indexes.
- Python recursion runs on a larger stack, so a few thousand frames complete before **E2797**.
- Shipped `examples/` are `elang fmt`-clean.

## 3.0.0

### Breaking changes

- CLI file runs default to `--runtime auto` instead of the Python tree-walker.
- Peeled standard-library names are hidden from the default prelude since 2.3.0. Import them from `std/…`, or pass `--full-prelude` for the legacy names.
- Untyped assignment such as `name = "x"` now declares the name by inference. In 2.2.1 the same statement raised `E1011: Variable 'name' is not declared`.

Rust bytecode VM via CLI **`--runtime auto` (default)** when `echo_vm` is installed: single-file programs run native; import graphs and native gaps fall back to the Python walker. Strict `--runtime native` / force `--runtime python` remain. REPL stays on the Python tree-walker. WASM stays held.

Runtime:

- Versioned Echo bytecode chunk format v1 (consts, functions, **class table**, code, lines) — `docs/project/bytecode-vm.md`
- Python AST → bytecode compiler + **module linker**; `HOST_CALL` trampoline into Python Host/builtins
- Control: `break` / `continue` / `fail`; `switch` (literal + type arms; destructuring arms **E3901**)
- Modules: `import` / `export` → one linked chunk (local + `std/…`)
- Classes: fields, methods/`this`, type methods, construction; `interface` / `implements` / `priv` / lambdas → **E3901** (auto falls back to python)
- Default `--runtime auto`: native when `echo_vm` present; on missing extension or **E3901**, fall back to python; say output goes through Python stdout
- Optional wheel package **`echo-vm`** (CI `.github/workflows/wheels.yml`). `echo-vm` is not on PyPI, so `echolang[native]` does not install it. Install the extension with `maturin develop` or from a built wheel.
- Gates: `pytest -m native`, `python tools/native_release_gate.py`

## 2.3.0

### Breaking changes

- Peeled standard-library names are no longer in the default prelude. Import them from `std/…`, or pass `--full-prelude`.
- Untyped assignment such as `name = "x"` declares the name by inference instead of raising `E1011`.

Learnability Next + polish (X8 / X3 / X1 / X2 / X4 / X6 / X7 / L5). X5 test DSL stays held.

Language:

- Local type inference for literal / class-construction initializers (`x = 5` → `int`); params/returns stay annotated; `null` still needs a type
- Optional statement-ending `;` when a newline ends the statement (formatter still emits `;`)
- Index compound assignment (`a[i] += v`) and `if` as an expression (`if c { a } else { b }`, else required)

CLI / tooling:

- `elang new <path>` scaffolds `main.echo`, `main_test.echo`, README (require-std default)
- `--level 1..4` staged language subset (omit for full language)
- `elang fmt --diff` prints a unified diff and exits 1 when dirty (does not write); `--write` is an explicit in-place rewrite alias
- LSP `textDocument/completion` (keywords, prelude builtins, best-effort locals) and `signatureHelp` for builtin calls (trigger on `(` / `,`)
- Profile harness `tools/profile_echo.py` + notes in `docs/project/profile-notes-x6.md` (no slot/cache this pass)

## 2.2.2

Unicode, I/O, and host isolation hardening. Third **2.2** slice. Failure model unchanged. No new language syntax.

Host / builtins:

- `writeFile` encodes contents to UTF-8 before opening the destination, so surrogate-escaped env / path strings abort with **E2803** without truncating or creating an empty file
- `readFile` / `copyFile` reject FIFOs and device nodes instead of hanging until EOF
- `say()` prints non-UTF-8 file names and env values without crashing on a UTF-8 terminal
- `cwd()` / `run()` abort cleanly when the working directory cannot be resolved
- `ECHO_STD_ROOT` symlink cycles abort as module / std path errors instead of a Python traceback
- `run()` uses only `Host.environ` (or a frozen snapshot of the process env), so a custom host cannot leak later mutations of `os.environ`

Language / encode path:

- Nested functions no longer inherit an enclosing loop’s `break` / `continue` frame; calling them outside a loop aborts with **E1004** instead of leaking `BreakSignal` / `ContinueSignal`
- Unpaired UTF-16 surrogates from `parseJson` / `yamlParse` (e.g. `\uD800`) are rejected; well-formed pairs normalize to scalar Unicode
- `urlEncode` / `urlQuery` / `base64Encode` / HTTP url, body, and headers map remaining `UnicodeEncodeError` to Echo errors

Docs:

- VitePress docs deps bumped (`vite` / `vue` / `source-map-js`) for Dependabot advisories
- Home landing “Latest” version badge corrected (was stuck on 0.8.8)

## 2.2.1

Crash hardening and path safety. Second **2.2** slice. Failure model unchanged. No new language syntax.

Host / builtins:

- Reject oversized integers so parse, print, diagnostics, `ask`, `exit`, `repeat` / `pad`, `rangeList`, and regex `{n}` counts cannot crash the interpreter
- Reject unbounded recursion on deeply nested expressions and function calls (`RecursionError` → Echo abort)
- Reject NUL bytes and non-HTTP URLs so host builtins / `httpGet` cannot crash
- Reject cyclic symlinks so file builtins cannot crash with Python traceback
- `removeFile` / `removeTree` no longer delete through symlinks; `removeTree("")` and `removeTree("..")` cannot wipe the working directory or parent
- `exit()` rejects status values that do not fit in a C `long`
- `order()` stays safe when the comparator mutates the list; string allocation failures in `repeat` / `pad` abort cleanly

Language / tooling correctness:

- Unescape `switch` string arms and hash-literal keys so escaped literals match and `elang fmt` stay consistent
- Keep `elang fmt` from rewriting overflowed floats as `inf`, or breaking strings that contain quotes
- Lexer rejects deeply nested interpolations and interpolation quotes that end with a backslash instead of crashing
- CLI rejects unreadable source files instead of crashing
- Formatter string-wrap path is valid on Python 3.10 / 3.11 (no backslash inside f-string expressions)

## 2.2.0

Desktop IDE. Opens the **2.2.x** series. Failure model unchanged. No new language syntax.

- `elang ide [file]` opens a Tk desktop editor (edit → Run → output); optional file argument
- Editor: line numbers, Echo syntax highlighting, current-line highlight, two-space indent, auto-indent after `{`
- Output pane separates stdout from stderr, with a run-status pill and elapsed time
- Runs the unsaved buffer in-process; programs with `import` save first so the module loader sees the same text
- New package `echo.ide` (`runner.run_source` is headless and testable); Tkinter only, no new PyPI dependency
- Missing Tkinter prints an install hint and exits 1 instead of a traceback

Fixes:

- `httpGet` decodes responses with an unknown charset instead of aborting
- `yamlParse` rejects cyclic YAML aliases instead of recursing until the interpreter dies

Docs:

- New beginner path: nine `learn/` lessons, three `practice/` pages, and `start/choose-your-path`
- Playground page / UI refactor; obsolete `echo_documentation.md` moved under `archive/`

## 2.1.9

Series close (docs / examples). Closes the **2.1.x** series. No new language syntax. Failure model unchanged.

- Public message: **2.1 = YAML + LSP stub + std maturity on 2.0 modules**
- README + matrix + roadmap / known limitations mark **2.1.0–2.1.9** complete
- Example `examples/yaml_and_math.echo` (playground-safe YAML + `std/math` + `trace`); playground **YAML & math** demo
- Mini-programs + playground page note the full **2.1** surface

## 2.1.8

Docs generator expansion. Ninth **2.1** slice. Failure model unchanged. No new language syntax.

- `tools/sync_builtins.py` also generates `docs/reference/std-inventory.md` (modules + exports)
- `--check` covers std inventory drift; VitePress nav links the page
- Builtin inventory cross-links to std inventory

## 2.1.7

CLI std inventory. Eighth **2.1** slice. Failure model unchanged. No new language syntax.

- `elang std` lists install-tree `std/…` modules (honors `ECHO_STD_ROOT`)
- `--count`, `--exports` (export names per module), `--path` (resolved std root)
- Pairs with `elang builtins`; help epilog includes `std`

## 2.1.6

Further std peel. Seventh **2.1** slice. Failure model unchanged. No new language syntax.

- `std/math` — `abs` / `floor` / `ceil` / `min` / `max`
- `std/random` — `random` / `randomInt`
- `std/time` also exports `now` / `wait`; `std/os` also exports `run`
- Prelude dual-path unchanged; `--require-std` hides the new peeled names too

## 2.1.5

Debugger polish beyond `watch`. Sixth **2.1** slice. Failure model unchanged. No new language syntax.

- On abort, CLI / `echo test` print a `Stack:` dump of active call frames (newest first); top-level aborts omit the section
- `trace(value)` / `value.trace()` prints `TRACE: …` and returns the value unchanged
- Not a stepper / breakpoints product

## 2.1.4

Editor LSP client. Fifth **2.1** slice. Failure model unchanged. No new language syntax.

- VS Code / Cursor extension starts `elang lsp` via `vscode-languageclient` (hover, go-to-definition, live diagnostics)
- Setting `echo.lsp.enabled` (default true); CLI path still `echo.path`
- Task problem matchers and Check / Lint / Test commands remain as a fallback
- Extension folder: run `npm install` once after clone

## 2.1.3

LSP goto-definition. Fourth **2.1** slice. Failure model unchanged. No new language syntax.

- `textDocument/definition` for local bindings (functions, params, variables) and imported names
- Import targets resolve via the **2.0** module resolver (`std/…` and relative paths)
- Builtins still have no source location (hover remains the surface)

## 2.1.2

Thin LSP stub. Third **2.1** slice. Failure model unchanged. No new language syntax.

- `elang lsp` — stdio JSON-RPC language server
- `textDocument/publishDiagnostics` from Lexer / Parser / SemanticAnalyzer (and `ModuleLoader.check` when the file exists on disk)
- `textDocument/hover` for prelude builtins (signature via `format_type`)
- Not a full IDE language server; goto-def and editor client follow in **2.1.3** / **2.1.4**

## 2.1.1

YAML `yamlParseOr` + docs. Second **2.1** slice. Failure model unchanged.

- `yamlParseOr(text, fallback)` — invalid YAML returns `fallback`; non-`str` text still aborts (**E2855**)
- Method form: `text.yamlParseOr(fallback)`
- Documented in failure-model twins table and built-in methods; `std/yaml` exports the twin

## 2.1.0

YAML helpers. First **2.1** slice. Failure model unchanged. Depends on PyYAML.

- `yamlParse(text)` / `yamlWrite(value)` — YAML ↔ Echo hashes / lists / scalars
- Method form: `"n: 1".yamlParse()`; bad types or invalid YAML → **E2855**
- Canonical import: `import yamlParse from "std/yaml"` (prelude dual-path; peeled under `--require-std`)
- `yamlParseOr` deferred to **2.1.1**

## 2.0.9

Series close (docs). Closes the **2.0.x** series. No new language syntax. Failure model unchanged.

- Public message: **2.0 = path resolution + std modules, not a package manager**
- README + module-semantics + capability matrix mark **2.0.0–2.0.9** complete
- Roadmap / priority / known limitations move next work to **2.1.x** (YAML + LSP stub)

## 2.0.8

Docs / examples / playground for multi-file + `std/…`. Ninth **2.0** slice. Failure model unchanged. Playground still denies files / `run` / HTTP.

- `examples/std_imports.echo` + playground **std/… imports** demo
- `examples/modules_demo/` nested + `./` + `std/meta` CLI demo
- Playground worker loads `std/*.echo` and supports `import … from "std/…"`
- Mini-programs + playground page note multi-file vs `std/…`

## 2.0.7

Prelude policy (core vs std). Eighth **2.0** slice. Failure model unchanged. Default prelude unchanged.

- Document **core** prelude vs peeled **std/…** families (`PEELED_STD_BUILTIN_NAMES`)
- Optional `Host.require_std` / CLI `--require-std` hides peeled names from the prelude; import them from `std/…` instead
- `elang check --require-std` and `elang builtins --require-std` honor the same policy
- Install-tree `std/…` modules always see the full builtin set so dual-path re-exports keep working
- Method form on values (e.g. `"x".regexMatch(...)`) is unchanged

## 2.0.6

Peel regex + dates into `std/re` and `std/time`. Seventh **2.0** slice. Failure model unchanged.

- `std/re` — `regexMatch` / `regexFind` / `regexReplace` / `regexSplit`
- `std/time` — `formatTime` / `parseTime` / `days` / `hours` / `minutes`
- Prelude still exposes the same names (compatibility window; stricter policy in **2.0.7**)

## 2.0.5

Peel files / JSON / env into `std/fs`, `std/json`, and `std/os`. Sixth **2.0** slice. Failure model unchanged. Host `allow_files` / `allow_run` unchanged.

- `std/fs` — `readFile` / `readFileOr` / `writeFile` / `fileExists` / `isDir` / `listFiles` / `mkdir` / `mkdirAll` / `removeFile` / `removeTree` / `copyFile` / `pathJoin` / `cwd`
- `std/json` — `parseJson` / `parseJsonOr` / `writeJson`
- `std/os` — `env` / `envOr` / `args`
- Prelude still exposes the same names (compatibility window; stricter policy in **2.0.7**)

## 2.0.4

Peel URL + Base64 into `std/url` and `std/base64`. Fifth **2.0** slice. Failure model unchanged.

- `import urlEncode / urlDecode / urlJoin / urlQuery from "std/url"`
- `import base64Encode / base64Decode from "std/base64"`
- Prelude still exposes the same names (compatibility window; stricter policy in **2.0.7**)

## 2.0.3

Peel HTTP into `std/http`. Fourth **2.0** slice. Failure model unchanged. Host `allow_http` unchanged.

- `import httpGet / httpPost / httpGetOr / httpPostOr / httpOk / httpRedirect from "std/http"`
- Prelude still exposes the same names (compatibility window; stricter policy in **2.0.7**)
- Method form on strings and existing HTTP semantics unchanged

## 2.0.2

Stdlib search path. Third **2.0** slice. Selective `import` / `export` unchanged. Failure model unchanged. No package registry.

- `import … from "std/…"` resolves from the Echo install tree (`echo/std/`), not the importer’s directory
- Seed module `std/meta` (`stdOk`, `stdName`) proves the path; builtin peels start in **2.0.3**
- `"./std/…"` still resolves beside the importer; bare `"std"` is **E3001**
- Override root with `ECHO_STD_ROOT` or `ModuleResolver(std_root=…)` (tests / packaging)

## 2.0.1

Import cycle / resolver diagnostics polish. Second **2.0** slice. No new language syntax. Failure model unchanged.

- **E3002** names the looked-for path (`looked for lib/nope.echo`) and points at the importing `import` line
- **E3001** adds specific hints (omit `.echo`, relative paths only, `..` only at the start)
- **E3003** cycle labels distinguish nested same-basename modules (`lib/a.echo -> pkg/a.echo`, not `a.echo -> a.echo`)
- Document module codes **E3001**–**E3005** in errors-and-troubleshooting

## 2.0.0

Relative / nested import paths. Opens the **2.0.x** series (modules beyond siblings + stdlib peel). Selective `import` / explicit `export` unchanged. Failure model unchanged. No package registry.

- Specifiers may use `"./…"`, `"../…"`, and nested segments (`"lib/math"` → `lib/math.echo` beside the importer)
- Bare sibling names (`"math"`) stay valid; `.echo` is still implied and must not appear in the specifier
- Absolute paths, mid-path `..`, empty segments, and trailing `/` are **E3001**; missing files remain **E3002**
- Module identity remains the canonical absolute file path (bare and `./` forms that resolve to the same file are one module)

## 1.1.9

Series close (docs / examples). Closes the **1.1.x** series. No new language syntax. Failure model unchanged.

- README + language tour + mini-programs reflect the full **1.1** surface (HTTP, URL, Base64, `elang builtins`)
- Example `examples/url_and_base64.echo` (playground-safe); playground “URL & Base64” demo updated
- Capability matrix / roadmap / known limitations mark **1.1.x** complete through **1.1.9**

## 1.1.8

CLI builtin inventory polish. Eighth **1.1** slice. No new language syntax. Failure model unchanged.

- `elang builtins` lists sorted prelude names; `--count` prints the total
- Top-level `-h` epilog lists subcommands; `-V` is a short alias for `--version`

## 1.1.7

`base64Encode` / `base64Decode`. Seventh **1.1** slice. Failure model unchanged.

- `base64Encode(text)` / `base64Decode(text)` — UTF-8 ↔ standard Base64 via stdlib `base64`
- Method form on strings; bad types or invalid Base64 → **E2854**
- No new PyPI deps

## 1.1.6

Thin docs generator / builtin sync. Sixth **1.1** slice. No new language syntax. Failure model unchanged.

- `tools/sync_builtins.py` generates `docs/reference/builtin-inventory.md` and refreshes TextMate + playground `BUILTINS` from `builtin_names()`
- `--check` mode fails CI-style when those surfaces drift
- Tests require every runtime builtin to appear in built-in-methods docs

## 1.1.5

Playground HTTP / host-policy docs. Fifth **1.1** slice (extended series continues through **1.1.9**). No new language syntax. Failure model unchanged.

- Document CLI vs playground `Host` flags (`allow_files` / `allow_run` / `allow_http`, empty env)
- Playground page and UI note that files, processes, and HTTP are denied (**E2801**)
- Playground example for URL helpers + `httpOk` / `httpRedirect` (no live HTTP)
- Defaults unchanged: playground stays locked down; CLI stays permissive

## 1.1.4

Error-message / code pass. Fifth **1.1** slice. No new language syntax. Failure model unchanged.

- Document host / scripting codes **E2801**, **E2850**–**E2853** in errors-and-troubleshooting
- Document `httpGetOr` / `httpPostOr` in the failure-model twins table
- Align URL / duration type-error wording with HTTP / regex style (`… must be a …`)

## 1.1.3

`watch` / abort diagnostics polish. Fourth **1.1** slice. No new language syntax. Failure model unchanged.

- `watch` mutation lines include a source location (`at file:line:col`)
- On abort, CLI and `echo test` dump current watched bindings under a `Watched:` section
- Empty watch set prints nothing extra

## 1.1.2

Thin URL helpers. Third **1.1** slice. Failure model unchanged. YAML deferred (no stdlib YAML; would need a dependency).

- `urlEncode(text)` / `urlDecode(text)` — percent-encoding via `urllib.parse`
- `urlJoin(base, path)` — resolve a relative path against a base URL
- `urlQuery(params)` — encode a string→string hash as an `application/x-www-form-urlencoded` query
- Method form works; bad types → **E2853**

## 1.1.1

HTTP request headers, status helpers, and `*Or` twins. Second **1.1** slice. Failure model unchanged.

- Optional trailing headers hash: `httpGet(url, headers)`, `httpPost(url, body, headers)`
- `httpGetOr(url, fallback[, headers])` / `httpPostOr(url, body, fallback[, headers])` — network failures return fallback; type / host-deny errors still abort
- `httpOk(status|resp)` / `httpRedirect(status|resp)` — 2xx / 3xx checks on an int or response hash
- Custom `Content-Type` in headers overrides the POST default (`text/plain; charset=utf-8`)
- Response hash shape unchanged; still **E2801** / **E2852**

## 1.1.0

HTTP GET/POST builtins. Opens the **1.1.x** series (HTTP + post-1.0 polish). Failure model unchanged.

- `httpGet(url) -> hash` with `{ status: int, body: str, headers: hash }`
- `httpPost(url, body) -> hash` — same shape; body is `str` (`text/plain; charset=utf-8`)
- Method form: `"https://…".httpGet()`, `"https://…".httpPost(body)`
- `Host.allow_http` defaults `True`; playground sets `False` → **E2801**
- Network / bad URL / bad types → **E2852**; non-2xx status returns the hash (does not abort)
- stdlib `urllib` only; no custom request headers yet (**1.1.1**)

## 1.0.0

Stable release. Marks the completed **0.8** OOP spine and **0.9** ergonomics / stdlib series as the public 1.0 language surface. No new language syntax. Failure model unchanged.

- Version **1.0.0** — same capabilities as **0.9.9**
- Preferred CLI remains **`elang`** (also `echolang`, `echo`); package **`echolang`** on PyPI
- Held items (inheritance, generics, packages, async, `try` / `catch`, HTTP, LSP-as-product) stay held

## 0.9.9

Thin dates builtins. Tenth **0.9** slice (scripting stdlib); closes the **0.9.x** series. Failure model unchanged.

- `formatTime(secs, pattern) -> str` — format unix seconds as UTC (`strftime`)
- `parseTime(text, pattern) -> int` — parse UTC text to unix seconds (`strptime`); naive patterns are treated as UTC
- `days(n)` / `hours(n)` / `minutes(n) -> int` — duration helpers in seconds
- Method form: `stamp.formatTime(pattern)`, `"…".parseTime(pattern)`, `1.days()`
- Bad types / invalid parse or format → **E2851**; no date object type; no local-timezone calendars; HTTP stays held

## 0.9.8

Union narrowing in `if type(...)`. Ninth **0.9** ergonomics slice. Failure model unchanged.

- `if (type(x) == "int") { ... }` narrows a simple-name union binding in the `then` branch
- Matching `else if (type(x) == "...")` narrows the same way; `else` excludes the guarded member
- `"int" == type(x)` is accepted; only simple names (not expressions) are refined
- Static assign of a union to a narrower member type is rejected (**E2001**) without a guard; `dynamic` still skips the static check
- Does not replace `switch` type arms; no full flow-sensitive typing

## 0.9.7

Regex builtins. Eighth **0.9** slice (scripting stdlib). Failure model unchanged.

- `regexMatch(text, pattern) -> bool` — search anywhere (`re.search`)
- `regexFind(text, pattern)` — first match string, or `null`
- `regexReplace(text, pattern, replacement) -> str` — replace all; `\1`-style groups allowed
- `regexSplit(text, pattern) -> list` — split on pattern
- Invalid pattern / non-string args → **E2850**; method form on strings works
- No regex object type; dialect is Python `re`

## 0.9.6

Recursive filesystem create/delete. Seventh **0.9** slice (scripting stdlib). Failure model unchanged.

- `mkdirAll(path)` — create directory and parents; existing directory is OK; file in the way aborts
- `removeTree(path)` — delete a file or directory tree; missing path aborts
- Existing `mkdir` / `removeFile` unchanged; playground `allow_files=False` denies both new builtins (**E2801**)

## 0.9.5

Class properties (`get` / `set`). Sixth **0.9** ergonomics slice. Failure model unchanged.

- Soft keywords: `get name(this) -> T { ... }` and `set name(this, value: T) { ... }`
- Field-style access: `obj.name` invokes the getter; `obj.name = v` / `obj.name += v` invoke the setter
- Get-only and set-only properties allowed (**E3217** for the missing side)
- `priv get` / `priv set` for per-accessor visibility (**E3215**)
- Property names cannot clash with fields or methods; `get`/`set` are not hard keywords (`fn set` still works)

## 0.9.4

Named `format()` placeholders. Fifth **0.9** ergonomics slice. Failure model unchanged.

- `{name}` placeholders resolve against a trailing hash: `"Hello {name}!".format({ name: "Echo" })`
- Mix with positional args: `"{0} scored {points}".format("Ada", { points: 42 })`
- Standalone `format(template, ...)` supports the same rules
- Missing trailing hash → **E2306**; missing key → **E2307**; no width/precision specs yet

## 0.9.3

Deep `clone()`. Fourth **0.9** ergonomics slice. Failure model unchanged.

- `list.clone()` / `hash.clone()` recursively copy nested lists and hashes (cycle-safe)
- Class instances support `.clone()` — new instance, same class, deep-copied fields
- Top-level primitives stay shared by value; unsupported types still **E2609**

## 0.9.2

Positional class construction. Third **0.9** ergonomics slice. Failure model unchanged.

- `Point(3, 4)` maps arguments to `new { ... }` fields in declaration order
- Trailing fields with defaults may be omitted (`Point(5)` when `y` defaults)
- Keyword args are rejected on this form — use `Point { x: 3, y: 4 }` for named fields
- Named construction unchanged; error code **E3216** for positional arity / kwargs misuse

## 0.9.1

`priv` visibility on class fields and methods. Second **0.9** ergonomics slice. Failure model unchanged.

- Spelling: `priv field: T;` inside `new { ... }`, and `priv fn name(...)` for instance/type methods
- Default remains public; private members are accessible only inside methods of the same class
- Construction may still set private fields (`Point { x: 1 }` when `x` is `priv`)
- Private methods do not satisfy `implements` / interface assignability
- Error code **E3215**

## 0.9.0

Compound assignment on class members. Opens the **0.9** ergonomics series. Failure model unchanged.

- `this.x += 1`, `obj.field *= 2`, and the other compound ops (`-=` `/=` `%=`) on fields — same operators as simple names
- Read-then-assign semantics; unknown field / non-class / `const` instance still error
- Example: `examples/bank_account.echo` uses `+=` / `-=` on balance

## 0.8.9

First public package release on PyPI (`echolang`). No new language syntax. Failure model unchanged.

- Version **0.8.9**; preferred CLI remains **`elang`** (also `echolang`, `echo`)
- Install: `pipx install echolang` (or `pip install echolang`)
- Docs / README install path points at PyPI; GitHub / clone install remains supported
- Language surface matches 0.8.0–0.8.8 documentation

## 0.8.8

Docs / examples / README release pass. Sixth 0.8 polish increment. No new language syntax. Failure model unchanged.

- README: classes/interfaces documented; stale “no classes” removed; PyPI install path prepared (`pipx install echolang` after 0.8.9)
- Installation + tour + language reference aligned through 0.8.7 surface
- Example: `examples/classes_and_interfaces.echo` and docs page Classes and Interfaces
- Capability matrix / known limitations / semantics notes through 0.8.8
- Highlighter keywords already include `new` / `implements`
- CLI: preferred command is **`elang`** (also registers `echolang` and `echo`)

## 0.8.7

Optional `implements` clause. Fifth 0.8 polish increment. Failure model unchanged.

- Spelling: **`class User implements Named { ... }`** (multiple: `implements A, B`)
- Optional — omitting it keeps inferred interface assignability (0.8.2)
- When present, the class must provide every listed interface’s methods with compatible signatures (**E3214**)
- Unknown interface / implementing a class / incompatible or missing method → **E3214**
- Still **no** `extends` / class inheritance
- Keyword **`implements`** (highlighter / docs synced)


## 0.8.6

Type methods (no `this`). Fourth 0.8 polish increment. Failure model unchanged.

- Spelling: **`fn origin() -> Point { ... }`** inside a class — no `this` ⇒ type method
- Call: **`Point.origin()`**; value: **`Point.origin`** is `fn() -> Point` (or with its params)
- Instance methods still require **`this`** as the first parameter
- Calling or binding a type method through an instance → **E3213**
- No `static` keyword; absence of `this` is the signal


## 0.8.5

Unbound methods. Third 0.8 polish increment. Failure model unchanged.

- Spelling: **`Point.length`** is an unbound `fn(Point, …) -> T`; call **`Point.length(p)`**
- Equivalent to **`p.length(…)`** when `p` is `Point`
- Method as value: **`raw: fn(Point) -> int = Point.length`**
- Bound form **`p.length`** unchanged (0.8.1)
- Unknown method on the class name → **E2704**
- No type methods without `this` yet (0.8.6)

## 0.8.4

Field defaults in `new { ... }`. Second 0.8 polish increment. Failure model unchanged.

- Spelling: **`x: int = 0;`** inside `new { ... }`
- Omitted fields use their default at construction (`Point {}`, `Point { x: 3 }`)
- Required fields without defaults still **E3209**; extras still **E3208**
- Defaults are expressions evaluated at construction time (same idea as fn parameter defaults)
- Construction field values (provided or defaulted) are type-checked (**E2001**)
- Defaults do not change assignability of the class type itself

## 0.8.3

Explicit `new { ... }` field block. First 0.8 polish increment. Failure model unchanged. Call site unchanged.

- Spelling: **`class Point { new { x: int; y: int; } ... }`** — fields live under **`new { ... }`**
- Construction stays **`Point { x: 3, y: 4 }`** (named fields; order free)
- Methods stay top-level in the class body (`fn …(this, …)`); may appear before or after `new`
- Bare top-level `x: int;` inside a class is a **parse error** (breaking within 0.8 polish)
- Empty classes may omit `new` (`class Marker { }`) or use `new { }`
- At most one `new` block per class
- Formatter emits `new { ... }` when the class has fields
- Keyword **`new`** (highlighter / docs synced)

## 0.8.2

`interface` (no class inheritance). Third 0.8 language increment — closes the 0.8 OOP spine. Failure model unchanged.

- Spelling: **`interface Named { fn name(this) -> str; }`** — method signatures only; no fields; no default bodies
- A class implements an interface by providing compatible methods (inferred; no `implements` clause)
- Class instances assignable to matching interfaces; interface → interface when the target’s methods are a subset
- Call / bound methods work through an interface-typed binding (`n: Named = user; n.name()`)
- `switch` on interfaces is not exhaustive by implementing classes — **`else` still required** (**E3210**)
- `export interface` / `import` supported
- No `extends` / class inheritance

## 0.8.1

Methods + `this`. Second 0.8 language increment. Failure model unchanged. No `interface` yet (0.8.2).

- Spelling: **`fn length(this) -> T { ... }`** inside a class (inline `=>` allowed)
- First parameter must be untyped **`this`** (implicitly the enclosing class); do not write `this: Point`
- Call: **`p.length()`** / **`p.move(1, 1)`** — receiver bound as `this`
- Method as value: **`p.length`** is a bound `fn` (same idea as `xs.map`)
- Methods may read/write fields through `this`; unknown method **E2704**
- No static methods, no unbound `Point.length`, no overloading

## 0.8.0

Nominal `class` + construction. First 0.8 language increment — opens the OOP series. Failure model unchanged. No methods / `this` (0.8.1). No `interface` (0.8.2).

- Spelling: **`class Point { x: int; y: int; }`** and construction **`Point { x: 3, y: 4 }`**
- Nominal type: `Point` is not interchangeable with a compatible `exact { ... }` hash (either direction)
- Exact fields on construct (**E3208** extras / **E3209** missing), same family as exact object types
- `type(p)` returns the class name (`"Point"`); field get/set via `.`; unknown field **E2704**
- `const` freezes the instance (**E3202** through the const name; **E3203** via another name)
- Destructure as hash-shaped; equality is field-wise; usable in unions and `switch` type arms
- `export class` / `import` binds the type (no runtime value for the class name itself)
- Empty classes allowed (`class Marker { }`)

## 0.7.9

Param `const`. Tenth 0.7 language increment — closes the 0.7.0 gap where parameters stayed mutable. Failure model unchanged. **0.7 polish is complete.** No classes (0.8).

- Spelling: **`fn f(const xs: list) { ... }`** and lambdas **`fn(const xs: list) { ... }`**
- Same rules as binding `const`: no reassignment (**E3201**), no in-place mutation through that name (**E3202**), `use mut` rejected (**E3204**)
- Bound list/hash is **frozen** (shared identity — caller's value is frozen too; later mutation via another name aborts **E3203**)
- Works with defaults, variadics (`const xs: int...`), and destructuring params (`const [a: int, b: int]`)
- Formatter prints `const` before the parameter

## 0.7.8

Hash destructure rest. Ninth 0.7 language increment — polish on 0.7.1. Failure model unchanged. No param `const` yet (0.7.9). No classes.

- Spelling: **`{ id: int, rest: dynamic... }`** — fixed keys bind as usual; leftover keys bind as a **`hash`** named `rest`
- `T...` is the value type for each leftover entry (same idea as list rest element type). Binding type is always `hash`
- Rest must be last. No `as` rename on the rest field (`{ id as extras: dynamic... }` is a parse error)
- Assignment omits types: **`{ id, rest... } = user;`**
- Empty leftovers bind `{}`. Works in declarations, assignment, function parameters, and `switch` hash arms
- Compose with 0.7.7 rename on fixed fields: `{ id as userId: int, rest: dynamic... }`

## 0.7.7

Hash destructure rename. Eighth 0.7 language increment — polish on 0.7.1. Failure model unchanged. No hash rest (still later). No classes.

- Spelling: **`{ id as userId: int }`** — key stays `id`, binding is `userId`. Same-name stays `{ id: int }`
- Assignment omits types: **`{ id as userId } = user;`**
- Works in declarations, assignment, function parameters, and `switch` hash arms
- Keyword **`as`** (exact token; `asInt` and other identifiers stay valid)
- Formatter prints `id as userId: int`. Highlighter treats `as` like `in` / `by`

## 0.7.6

`switch` on values. Seventh 0.7 language increment. Statement-form value dispatch for literals, union member types, and 0.7.1 destructuring. Keyword is **`switch`**, not `match` (`match` stays reserved for a held error/`Result` form). Failure model is unchanged — a failed pattern tries the next arm; abort inside an arm still aborts. No expression-form `switch`.

- Spelling: `switch x { 0 { ... } 1 { ... } else { ... } }`
- Arms: literal equality (`0`, `"ok"`, `true`, `null`), type patterns (`int { }`, `int n { }`), list/hash destructuring (`[a: int, b: int] { }`, `{ id: int } { }`)
- `else` required unless arms exhaust a typed bool (`true` and `false`) or every member of a typed union via type patterns (**E3210** otherwise)
- Soft match: wrong length/key/type on a pattern does not abort the `switch`; the next arm runs. Aborting inside a chosen arm still aborts
- Formatter prints `switch`. Highlighter treats `switch` as a control keyword

## 0.7.5

Union types. Sixth 0.7 language increment. `T | U` is a typed alternative to `dynamic`. Failure model is unchanged — unions are not `Option` / `Result`, and there is no error recovery. No `switch` (0.7.6). No control-flow narrowing yet (`if type(x) == "int"` does not narrow).

- Spelling: `int | str` in type position (`||` stays boolean or). Spaces optional. Members flatten; duplicates drop (`int | str | int` is `int | str`)
- Members may be builtins (`int`, `str`, `bool`, `float`, `list`, `hash`, `dynamic`, `void`), aliases, `fn(...)`, `{ ... }`, and `exact { ... }`
- Assignability: a value is assignable to a union if it matches **any** member. A union is assignable to `C` if **every** member is assignable to `C`. Union to union: each source member is assignable to some target member. `dynamic` still accepts everything
- Echo has no `null` type (`null` is a value typed as `dynamic`). `str | null` does not parse. Prefer `str | void` when a binding may hold `null`. Unions do not add Option
- Runtime assignment / arguments / returns use `matches_type` against any branch. Mismatches report existing codes (**E2001** declarations/assignments, **E2706** arguments, and related return checkpoints)
- Formatter prints `int | str`. Highlighter treats `|` as an operator in types

## 0.7.4

Range as a value. Fifth 0.7 language increment. `start...end` and `start..end` are expressions that produce a `list` of `int`, matching `for` / `rangeList` / `rangeListInclusive`. Failure model is unchanged. No unions or `switch`.

- Exclusive `0...5` is `[0, 1, 2, 3, 4]`; inclusive `0..5` is `[0, 1, 2, 3, 4, 5]`
- Optional `by step` in expression position: `0...10 by 2`, same step rules as `for` (`by 0` aborts)
- Empty when that `for` would not iterate (`0...0` is `[]`; `0..0` is `[0]`)
- Type is `list` (of `int`). Non-int bounds abort like `for` (analyzer rejects clear literal non-ints as **E1015**)
- `for i: int in 0...10` stays the dedicated numeric loop and does not allocate a list. `foreach i: int in 0...10` iterates the allocated list value
- Keep `rangeList` / `rangeListInclusive`; they remain valid and produce the same values as the exclusive / inclusive expressions (step `1`)
- Slice syntax stays colon (`xs[1:4]`); `xs[0...10]` indexes with a list and is a type error

## 0.7.3

Builtins as values. Fourth 0.7 language increment. Named standalone builtins are first-class `fn` values: assign, pass, return, and store them. Failure model is unchanged. No range-as-value, unions, or `switch`.

- Referring to `say`, `map`, `type`, and the other standalone builtins without calling them yields a function value. `say("hi")` and `xs.map(f)` still call as before
- The value’s type is a `fn(...)` matching standalone arity. Variadic builtins are `fn(dynamic...) -> void` (`say`, `eprint`) or `fn(dynamic...) -> str` (`format`, `pathJoin`). Echo has no `null` type, so those returns use `void`. Fixed-arity names use real types where practical (`map`: `fn(list, fn(dynamic) -> dynamic) -> list`; `abs`: `fn(dynamic) -> dynamic` because it accepts int and float). Assignment to a compatible narrower type is allowed (`fn(str) -> dynamic = say`, `fn(list, fn(int) -> int) -> list = map`, `fn(int) -> int = abs`)
- Method form without a call is also a value: `xs.map` is a bound `fn` that already has the receiver. Unknown properties still report **E2704**. Some mutating names (`push`, `pull`, …) remain method-oriented at the call site; prefer `xs.push` over a bare `push`
- `type(say)` is `"fn"`. Equality is by builtin identity/name: `say == say` is true; aliases compare equal to the same builtin. Bound methods compare equal when they wrap the same builtin and the same receiver object
- `const print: fn(str) -> dynamic = say;` cannot be reassigned (**E3201**). The builtin itself is not a mutable object
- Host-denied builtins are still values; **calling** them still aborts **E2801**
- Dispatch builtins such as `filter` (list vs hash) keep runtime dispatch on the first argument / receiver

## 0.7.2

Exact object types. Third 0.7 language increment. Open object types remain open, and exactness does not freeze values. No unions, `switch`, builtins-as-values, range-as-value, or `#{ ... }` syntax.

- `exact { id: int, name: str }` is available inline and in aliases: `type User = exact { id: int, name: str };`
- Exact types require every declared field with its declared type and reject undeclared fields. Nested exact object types are checked recursively
- Exact-shape checks apply at declarations, assignments, function arguments and returns, destructured bindings, and `foreach` bindings
- An exact object type is assignable to a compatible open object type. An open object type is not assignable to an exact type
- Extra fields on an exact type report **E3208**; missing fields report **E3209**. Other type mismatches continue to report the existing checkpoint-specific type error
- `exact` is a formatter-preserved and editor-highlighted keyword

## 0.7.1

Destructuring. Second 0.7 language increment. Failure model is unchanged. No `as` rename, hash rest, exact objects, unions, `switch`, builtins-as-values, or range-as-value.

- List declare: `[a: int, b: int] = pair;`. Hash declare: `{ id: int, name: str } = user;` (keys match field names)
- `const [lo: int, hi: int] = bounds;` freezes each bound value the same way as `const`
- Assignment to already-declared names omits types: `[a, b] = pair;` and `{ id, name } = user;`
- Function parameters: `fn add([a: int, b: int]) -> int` (one `list` argument) and `fn greet({ name: str }) -> str` (one `hash` argument)
- List rest is last, Echo variadic style: `[head: int, rest: int...] = xs` binds `rest` as a `list` of `T`. No hash rest
- Length/shape mismatch aborts (**E3205**), or is a semantic error when the right-hand side is a list/hash literal. Extra list elements without rest abort. Missing hash keys abort (**E2711**, same as `user["x"]`). Extra hash keys are ignored (exact objects are 0.7.2)
- Wrong container type is **E3206** (expected list) or **E3207** (expected hash)
- Nested list patterns such as `[[a: int], b: int]` are supported. No `as` rename
- Playground and highlighter samples include destructuring

## 0.7.0

`const` bindings. First 0.7 language increment. Failure model is unchanged. No destructuring, exact objects, unions, `switch`, builtins-as-values, or range-as-value.

- Spelling is `const name: T = expr;`. Type annotation is required, same as ordinary `name: T =`. The binding must be initialized (`const x: int;` is a parse error)
- Reassignment (`x =`, `x +=`, and the other compound assigns) is a semantic error **E3201**
- In-place mutation through that name (`push`, `xs[i] =`, hash field set, and other mutating builtins) is a semantic error **E3202**
- The bound list or hash is **frozen**. Passing it into a function that mutates it, or aliasing it to a mutable name and mutating, aborts **E3203**. Reading, iterating, and helpers that return a new value (`map`, `unique`, `clone`) are fine
- `export const name: T = expr;` is supported. Ordinary (non-const) exports keep Model A shared mutable identity
- `use mut` on a const binding is **E3204**. `watch` on a const name is legal and will not fire from that binding
- Function parameters stay mutable. `const` on parameters is not in 0.7.0
- Nested collections reached through a different mutable name are not deep-frozen
- Playground and highlighter treat `const` as a keyword

## 0.6.9

Four items in one release: function types honor trailing defaults, list `flatten`, list `partition`, and `echo test --json`. Last 0.6.x slice. No new keywords. Failure model is unchanged. No first-class builtins, `const`, or destructuring.

- A function with trailing defaults is assignable to the full-arity type and to a narrower type that omits those defaulted parameters. Types still spell `fn(int) -> int` (no `?` or default markers). `fn(x: int, y: int = 0) -> int` matches `fn(int) -> int` and `fn(int, int) -> int`, not `fn() -> int`. Calls through the narrower type pass only provided args; defaults apply at call time. Required parameters and variadics still have to match
- `flatten(items: list) -> list` / `items.flatten()` concatenates **one** level of nested lists into a new list. Empty list is `[]`. A top-level non-list element is `E2846`. Input is not mutated. Keyword `items:`
- `partition(items: list, f) -> list` / `items.partition(f)` returns `[matches, rest]`. Unary `f` must return `bool` (`1` is not kept; `E2831`). Empty list is `[[], []]`. Callback abort still aborts. Input is not mutated. Non-function `f` is `E2847`; wrong arity is `E2848`. Keywords `items:` / `f:`
- `echo test --json` writes a machine-readable JSON report to stdout (totals plus per-unit name / pass / fail, with failure message and location when present, and `skipped` from `-run`). Human unit lines and the summary are omitted. Composes with `-run` / `--run` and `--plain`. Exit codes stay 0 / 1 / 2. `echo test.echo` still runs that file
- Playground highlighting tracks `flatten` and `partition`

## 0.6.8

Four items in one release: `echo test -run`, list `chunk`, `rangeList` / `rangeListInclusive`, and hash `mapValues` / `filter`. No new keywords. Failure model is unchanged. No function-type defaults or first-class builtins. `0...10` is still not a list value.

- `echo test -run PATTERN` / `--run PATTERN` runs only zero-arg `fn testXxx()` units whose **function names** match a case-sensitive glob (`*` and exact). `*Add*` matches `testAdd`; `testAdd` matches only `testAdd`. Not file names. Non-matching units are skipped (not failed). A file with no matching units is skipped and does not fail (`0 passed, 0 failed` if nothing ran). Directories / `*_test.echo` still apply. `--plain` is unchanged. `echo test.echo` still runs that file
- `chunk(items: list, size: int) -> list` / `items.chunk(size)` splits into a new list of lists of length `size`; the last chunk may be shorter. Empty list is `[]`. `size` must be an `int` `>= 1` (`E2842`). Input is not mutated. Keyword `items:` / `size:`
- `rangeList(start, end) -> list` is the same integers as `for i in start...end` (exclusive end, step `1`). `rangeListInclusive(start, end)` matches `start..end` (inclusive end). Empty when the `for` would not iterate. Returns a `list` of `int`. Not `0...10` as a value. Keywords `start:` / `end:`. Bounds that are not convertible to `int` abort (`E2843`)
- `mapValues(h, f)` / `h.mapValues(f)` returns a new hash with the same keys; `f` is unary `f(value) -> newValue`. Non-function `f` is `E2844`; wrong arity is `E2845`. Empty hash is `{}`. Input is not mutated. Insertion order is preserved (hashes already preserve it)
- `filter` keeps hash entries where unary `f(value)` is **bool** `true` (not `1`), same rule as lists. Standalone `filter(items, f)` and `items.filter(f)` dispatch on the first argument / receiver: `list` or `hash`. Callback abort still aborts. Codes `E2829`–`E2831` unchanged
- Playground highlighting tracks `chunk`, `rangeList`, `rangeListInclusive`, and `mapValues`

## 0.6.7

List `zip` and `unique`. No new keywords. Failure model is unchanged. No function-type defaults or first-class builtins. `unique` was originally queued as 0.6.8 and ships here.

- `zip(left: list, right: list) -> list` returns a new list of 2-element lists `[left[i], right[i]]`. Length is `min(len(left), len(right))`; unequal lengths are not an error. Empty either side is `[]`. Inputs are not mutated
- Method form: `left.zip(right)`. Keywords `left:` / `right:` on the standalone call. List only. No N-way zip and no zipper callback
- `unique(items: list) -> list` returns a new list of first occurrences in original order, using Echo `==` (`true` is not `1`). Empty list is `[]`. Input is not mutated
- Method form: `items.unique()`. Keyword `items:` on the standalone call. List only
- `zip` / `unique` are calls, not assignable values
- Playground highlighting tracks `zip` and `unique`

## 0.6.6

Optional slice bounds on the `xs[1:4]` syntax from 0.6.0. Same abort rules as `slice()`. No step form. Failure model is unchanged. No zip, unique, or first-class builtins.

- `xs[a:]` omits end (`length`); `xs[:b]` omits start (`0`); `xs[:]` is `slice(0, length)` — a shallow list copy or the full string
- Colon is still required (`xs[]` is not a slice). Single index `xs[i]` is unchanged. There is no `xs[1::2]` step syntax
- Bounds still `[0, length]`, end exclusive, no negatives; out of range aborts. Lists and strings, matching `slice()`
- Formatter preserves omitted bounds (`xs[1:]`, not invented `0` / `len`)
- Playground Lambdas & lists example and highlighter sample include optional-bound slices

## 0.6.5

List `some` / `every` / `findIndex` on function values from 0.6.0. Same bool rule as `filter`. No new keywords. Failure model is unchanged — a callback that aborts still aborts the whole call. `find(value)` stays value search. No zip, optional slice bounds, or first-class builtins.

- `some(items: list, f: fn(T) -> bool) -> bool` is `true` if any element matches (`bool` only — not truthy `1`). Empty list is `false`
- `every(items: list, f: fn(T) -> bool) -> bool` is `true` if all elements match. Empty list is `true`
- `findIndex(items: list, f: fn(T) -> bool) -> int` is the first matching index, or `-1` if none
- Method form: `items.some(f)` / `items.every(f)` / `items.findIndex(f)`. List only. Input is not mutated. Short-circuit: `some` and `findIndex` stop on the first `true`; `every` stops on the first `false`
- `f` is a function value (named `fn` or lambda) with **exactly one** parameter. Defaults and extra variadics do not count toward that arity. Not a name string
- Non-`bool` callback result reuses `filter`'s `E2831`. Wrong callback type is `E2840`; wrong arity is `E2841`
- `some` / `every` / `findIndex` are calls, not assignable values
- Playground highlighting tracks `map` / `filter` / `reduce` / `forEach` / `flatMap` / `some` / `every` / `findIndex`, lambdas, `fn` types, `...` variadics, and `xs[1:4]`

## 0.6.4

List `flatMap` on function values from 0.6.0. No new keywords. Failure model is unchanged — a callback that aborts still aborts the whole call. No some/every, findIndex, or first-class builtins.

- `flatMap(items: list, f: fn(T) -> list) -> list` applies unary `f` to each element and concatenates the returned lists one level into a new list
- Method form: `items.flatMap(f)`. List only. Empty list returns `[]` and does not call `f`. Input is not mutated
- `f` is a function value (named `fn` or lambda) with **exactly one** parameter. Defaults and extra variadics do not count toward that arity. Not a name string
- Each callback result must be a `list` (`E2839`). Wrong callback type is `E2837`; wrong arity is `E2838`
- `flatMap` is a call, not an assignable value

## 0.6.3

List `forEach` on function values from 0.6.0. No new keywords. Failure model is unchanged — a callback that aborts still aborts the whole call. No flatMap, some/every, or first-class builtins.

- `forEach(items: list, f: fn(T) -> _) -> null` calls unary `f` on each element and discards the return value
- Method form: `items.forEach(f)`. List only. Empty list does not call `f` and returns `null`. Input is not mutated
- `f` is a function value (named `fn` or lambda) with **exactly one** parameter. Defaults and extra variadics do not count toward that arity. Not a name string
- Wrong callback type is `E2835`; wrong arity is `E2836`
- `forEach` is a call, not an assignable value

## 0.6.2

List `reduce` on function values from 0.6.0. No new keywords. Failure model is unchanged — a callback that aborts still aborts the whole call. No forEach, flatMap, fold twin, or first-class builtins.

- `reduce(items: list, init, f: fn(acc, item) -> acc) -> acc` folds `f` over `items` starting from required `init`
- Method form: `items.reduce(init, f)`. List only. Empty list returns `init` and does not call `f`. Input is not mutated
- `f` is a function value (named `fn` or lambda) with **exactly two** parameters. Defaults and extra variadics do not count toward that arity. Not a name string
- Each callback result must match `init`'s type (`E2834`). Wrong callback type is `E2832`; wrong arity is `E2833`
- `reduce` is a call, not an assignable value

## 0.6.1

List `map` / `filter` on function values from 0.6.0. No new keywords. Failure model is unchanged — a callback that aborts still aborts the whole call. No reduce/fold, flatMap, forEach, or first-class builtins.

- `map(items: list, f: fn(T) -> U) -> list` applies `f` to each element and returns a new list
- `filter(items: list, f: fn(T) -> bool) -> list` keeps elements where `f` returns `true` (`bool` only — not truthy `1`)
- Method form: `items.map(f)` / `items.filter(f)`. List only. Empty list returns empty list. Input is not mutated
- Wrong arity or type of `f` is a type/runtime error. `map` / `filter` are calls, not assignable values

## 0.6.0

Language release: first-class functions including lambdas, slice syntax, and user `fn` defaults plus variadics. Failure model is unchanged — callback or default expressions that abort still abort. No `map` / `filter`, `try` / `catch`, classes, or overloading.

- Named functions are values. Lambdas spell `fn(x: int) -> int { ... }` (inline `=>` also works). The function type is `fn(int) -> int`
- `order(comparator)` accepts a function value, a lambda, or a function name string
- Slice syntax `xs[1:4]` (colon, both bounds required) desugars to `slice(start, end)` with the same abort/bounds rules. `xs[1:]`, `xs[:4]`, and `xs[:]` are parse errors
- User `fn` default parameters (`punct: str = "!"`) and a trailing variadic (`parts: int...`, bound as a `list` of `T`) ship together. Defaults come before the variadic and are evaluated at call time when omitted
- Formatter, linter, REPL continuation (parens/brackets as well as braces), and highlighter track the new surface

## 0.5.9

Last 0.5.x tooling slice. `echo check` accepts the same multi-path layout as `fmt` / `lint` / `test`. No language change.

- `echo check [paths...]` analyzes files or recursively `*.echo` directories without running them. Explicit file paths always check
- Exit 0 if every file is clean; 1 if any file fails parse or semantic analysis. After a failure, continue so `echo check .` prints every diagnostic, then exit 1
- Missing path prints an error and exits 1; no path prints help and exits 2
- The first argument must be the word `check`; `echo check.echo` still runs a file named `check.echo`. `--plain` is unchanged
- Editor: **Echo: Check workspace** runs `echolang check --plain` on `${workspaceFolder}` with the `$echo` matcher. **Echo: Check file** remains

## 0.5.8

A small `echo lint` rule expansion. Same finding format. Not a second typechecker.

- New rules: `test-naming` (top-level `fn` that looks like a test but is not a zero-arg `testXxx` unit), `self-assign` (`x = x` / `x = x + 0` / `x = 0 + x`), and `unreachable-after-fail` (later statements in the same block after `fail(...)` or `return`)
- Unused parameters stay `unused-local`; there is no separate `unused-param` rule
- `unused-export` is not shipped: exports are for other files, and Echo has no file-local convention that would distinguish a dead export from a library API
- `redundant-parens` is not shipped: the parser drops grouping parentheses, so the AST cannot see what the formatter would omit
- Findings still print `path:line:col: rule: message`. Matcher `$echo-lint` is unchanged

## 0.5.7

Editor integration for the fmt / lint / test / check CLI (not an LSP).

- The VS Code / Cursor extension `echo-syntax-highlighter/` contributes tasks, problem matchers, and commands that run `echolang check` / `fmt` / `lint` / `test` with `--plain` so diagnostics land in the Problems panel
- Matchers cover `Error[E####]` / `Error:` plus `--> file:line:col` (check and parse errors), lint `path:line:col: rule: message`, and `echo test` failures that include a location
- Format Document shells out to `echolang fmt`; this is not a language server, completions, or jump-to-definition
- Install the Echo CLI (`echolang` on PATH). The Unix `echo` builtin is not the language

## 0.5.6

Native `echo test` product: expect-style helpers, file and function units, pass/fail summary. No new keywords. No `test "name" { }` syntax.

- `echo test [paths...]` runs files or recursively discovers `*_test.echo` in directories. Explicit file paths always run, even if they are not named `*_test.echo`. No path prints help and exits 2
- Zero-argument top-level `fn testXxx()` functions are separate units (Go-shaped). Other top-level statements run once as setup, or as the file unit when there are no `test*` functions
- `expect(cond, message)`, `expectEq(left, right, message)`, and `expectNeq(left, right, message)` record a failure and continue under `echo test`. Outside a test run they abort like `assert`. `cond` must be `bool`. Codes **E2826** / **E2827** / **E2828**
- `assert` / `fail` still abort the current unit. Later units still run. The runner exits 0 if every unit passed and 1 if any failed (including `exit(n)` with n ≠ 0)
- Summary lines look like `ok   path/foo_test.echo::testAdd` / `FAIL path/foo_test.echo::testSub` then `N passed, M failed`
- The first argument must be the word `test`; `echo test.echo` still runs a file named `test.echo`

## 0.5.5

`fail(message)` and `echo lint`. No new syntax. No `try` / `catch`.

- `fail(message)` always aborts with an Echo error; `message` must be `str`. Not recoverable. No `*Or` twin. Error code **E2825**
- `echo lint [paths...]` reports style findings without running the program: unused locals/functions/imports, comparison to boolean literals, redundant `by 1`, empty if/function bodies, and names that shadow builtins
- Dirty lint findings print `path:line:col: rule: message` and exit 1; a clean tree exits 0
- A directory argument lints `*.echo` recursively; parse errors use the same diagnostic as `echo check`; no path prints help and exits 2
- The first argument must be the word `lint`; `echo lint.echo` still runs a file named `lint.echo`. `fail` is a builtin, not a CLI command, so `echo fail.echo` still runs that file

## 0.5.4

Canonical `echo fmt`. No language change.

- `echo fmt [paths...]` rewrites Echo sources in place: 4-space indent, comments kept, `else if` flattening, parentheses from operator precedence
- `echo fmt --check` prints paths that would change and exits 1; already-formatted files exit 0
- A directory argument formats `*.echo` files recursively; no path prints help and exits 2
- Parse errors print the same diagnostic as `echo check` and do not write a broken file
- The first argument must be the word `fmt`; `echo fmt.echo` still runs a file named `fmt.echo`
- Number literals may be respelled (`1e3` → `1000.0`); strings are wrapped from raw lexemes and are not re-escaped

## 0.5.3

Fallback `*Or` twins for untrusted input. Aborting originals are unchanged. No `try` / `catch`. No `Result` type.

- `readFileOr(path, fallback)` returns file text on success and `fallback` for missing files, invalid UTF-8, directories, and other read OS errors
- Restricted hosts still deny `readFileOr` with E2801; a non-string path is still a type error
- `parseJsonOr(text, fallback)` returns the parsed value or `fallback` for invalid JSON; non-string text is still a type error
- `asIntOr(value, fallback)` / `asFloatOr(value, fallback)` return the converted number or `fallback` for unparseable strings, `null`, lists, and hashes
- `asIntOr(true, 0)` / `asFloatOr(true, 0.0)` stay type errors — bool has no twin
- `readFile`, `parseJson`, `asInt`, and `asFloat` still abort

## 0.5.2

REPL session state. One `echo` process keeps one environment for the lifetime of the REPL.

- Bindings, functions, and type aliases persist across submissions; builtins stay available
- Analyzer scope is seeded from prior successful submissions so later snippets can use earlier names
- A failed lex/parse/semantic/runtime submission does not drop earlier bindings; analyze failures are not executed
- A runtime error does not roll back the interpreter: `x: int = 1; bad();` may leave `x` assigned even though that submission failed
- `import` in the REPL loads sibling `.echo` files from the working directory into the session
- `use mut` works for variables declared earlier in the session
- `exit(code)`, EOF, `--plain`, and brace/triple continuation are unchanged

## 0.5.1

Harden the 0.5.0 CLI and restricted host. No new language features.

- REPL continues while `{` is unclosed and while a triple-quoted string is unterminated
- Empty REPL lines are ignored; `exit(code)` and EOF (Ctrl-D) leave without a Python traceback
- A failed REPL submission returns to the prompt instead of killing the process
- `echo test` with no path prints help and exits 2; `exit(2)` in a test file is a failed test; imports execute
- `Host.run_process` refuses to launch when `allow_run=False` (playground policy)

## 0.5.0

Language basics. Syntax and stdlib together: this is **0.5.0** because multiline strings and `.5` / scientific number literals change the grammar. Builtins-only would have been 0.4.4.

- `assert(cond, message)` aborts with an Echo error when `cond` is falsy; `message` must be `str`
- `copyFile(src, dest)` binary-copies a file; restricted hosts deny it
- `pathJoin(...)` joins 2+ path parts with pathlib; available in the playground
- `run(command, args)` runs a process without a shell and returns `{ code, stdout, stderr }`; `Host.allow_run` defaults true; playground sets `allow_run=False`
- `now()` returns unix time as `int` seconds
- `random()` is a float in `[0, 1)`; `randomInt(min, max)` is inclusive
- Triple-quoted `"""` / `'''` strings may span lines and still interpolate `${...}`
- Number literals `.5`, `1e3`, and `1e-3`; `5.` stays integer-then-dot
- `readLine()` reads one stdin line; EOF aborts
- `echo` with no file starts a REPL (`--plain` supported)
- `echo test path.echo` runs a file; exit 0 is pass

## 0.4.3

Host and stdlib depth. No new syntax.

- `mkdir(path)` creates the leaf directory only; missing parent, existing path, and a file in the way abort
- `removeFile(path)` deletes a file; missing paths and directories abort
- Restricted hosts deny `mkdir` and `removeFile` the same way they deny `readFile`
- String `indexOf` / `lastIndexOf` (missing → `-1`; empty part → `0` / length)
- String `repeat`, `padStart` / `padEnd`, and `replaceFirst`
- Numeric `abs`, `min(a, b)`, `max(a, b)`, `floor`, and `ceil` (reject `bool`)
- `eprint(...)` writes to stderr the same way `say` writes to stdout

## 0.4.2

Host completeness for scripts. No new syntax.

- `cwd()` returns the host working directory as a string
- `exit(code)` stops the program with that process code and no error diagnostic
- `isDir(path)` returns `bool` and does not abort when the path is missing
- `listFiles(path)` returns sorted directory entry names; missing paths and files abort
- Restricted hosts deny `isDir` and `listFiles` the same way they deny `readFile`

## 0.4.1

Stdlib and tooling depth. No new syntax.

- `join(separator)` on a list of strings
- `startsWith` / `endsWith` on strings
- `fileExists(path)` returns `bool` and does not abort when the file is missing
- `echo check file.echo` analyzes without executing
- Restricted hosts still deny `fileExists` the same way they deny `readFile`

## 0.4.0

Host and standard-library cut. No new syntax.

- `args()`, `env()`, `envOr()`, `readFile()`, `writeFile()`, `parseJson()`, `writeJson()`
- String/list `split`, `replace`, `contains`, `slice`; hash `has`
- `asInt` / `asFloat` reject `bool` (semantic correction)
- Failures still abort with Echo errors; playground denies files
- Not included: slice syntax, `try/catch`, function values, classes

## 0.3.0

File-based modules on top of the frozen v0.2.1 language.

- `import name from "module"` and `export` are the only module syntax
- Sibling `.echo` files resolve by bare name; `.echo` is implied
- Exports are explicit; imports are selective and flatten into module scope
- Imported bindings are immutable; imported collections share identity
- `use` / `use mut` keep their v0.2.1 meaning and never load modules
- Same-module writes still require `use mut` (no module-owned-state exception)
- Circular dependencies are rejected before any module initializes
- A program with no `import` keeps the single-file pipeline

## 0.2.1

Semantic cleanup under the frozen v0.2 pipeline.

- User-function keyword arguments are validated by the semantic analyzer
- Builtin arity checks for required standalone calls
- `foreach` only accepts lists and hashes
- `for` bounds reject `bool` and other non-numeric values
- `order()` of mixed types is an Echo type error
- Index assignment uses Echo index errors, not Python exceptions
- Error categories distinguish argument, index, and mutation errors

## 0.2.0

Architecture and correctness release.

- Documented language semantics
- Typed AST, semantic analyzer, and split runtime
- Lexical scoping and nested-block `use mut`
- Distinct `null` lookup and `bool` vs `int`
- Source locations and Echo error types
- Builtins removed from the lexer
- CLI `--version`
- Correctness fixes for comments, interpolation, `reverse`, `find`, `format`, `wait`, and `asInt`
