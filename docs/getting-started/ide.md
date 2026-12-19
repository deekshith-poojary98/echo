# Echo IDE

`elang ide` opens a lightweight desktop window for writing and running Echo programs—similar in spirit to Python's IDLE, with no separate editor setup required.

![Echo IDE window](/echo-ide.svg)

## Launching the IDE

Open an empty starter buffer (`say("Hello, Echo!");`):

```bash
elang ide
```

Open an existing file directly:

```bash
elang ide hello.echo
```

::: info Subcommand vs file name
The first argument must be the word `ide`. Running `elang ide.echo` executes a file named `ide.echo` instead of opening the desktop window.
:::

## Window layout and editor behavior

- **Toolbar:** **▶ Run**, **Open**, and **Save** buttons on the left; the current file name on the right (with a `•` dot when there are unsaved edits).
- **Editor pane:**
  - Line numbers in the left gutter, with the active line highlighted.
  - Live syntax highlighting for keywords, types, strings, numbers, comments, builtins, and calls.
  - **Tab** inserts two spaces (`  `).
  - **Enter** preserves the current line's indentation and adds two more spaces after `{`.
  - Buffers without `import` run straight from memory—you do not have to save first. If your program uses `import`, clicking **Run** prompts to save so Echo can resolve modules relative to the file on disk.
- **OUTPUT pane:**
  - Shows a status indicator (**● Ready**, **● Running…**, **● Finished in …s**, or **● Exited with code …**) and a **Clear** button.
  - `say(...)` output appears in normal text; `eprint(...)` and Echo error diagnostics appear in red.
  - Output streams in while the program runs, so prompts and progress appear immediately.
  - When a program calls `ask(...)` or `readLine()`, an input line appears under the output (status **● Waiting for input…**). Type your answer and press **Enter**; press **Ctrl+D** instead to signal end of input. Your answer is echoed into the output pane.
  - Drag the divider between the editor and **OUTPUT** to resize either pane.
- **Status bar:** displays the file path on the left, cursor position (`Ln …, Col …`), and the installed Echo version on the right.

## Keyboard shortcuts

| Action | macOS | Windows / Linux | Menu |
| --- | --- | --- | --- |
| Run program | `Cmd+R` or `F5` | `Ctrl+R` or `F5` | **Run → Run** |
| New buffer | `Cmd+N` | `Ctrl+N` | **File → New** |
| Open file | `Cmd+O` | `Ctrl+O` | **File → Open…** |
| Save file | `Cmd+S` | `Ctrl+S` | **File → Save** |
| Save As… | — | — | **File → Save As…** |
| Clear output | — | — | **Run → Clear Output** |
| Quit | `Cmd+Q` | `Ctrl+Q` | **File → Quit** |

If the buffer has unsaved changes, **New**, **Open**, and **Quit** ask for confirmation before discarding edits.

## What `elang ide` does not do

`elang ide` is intentionally a small, single-file scratchpad and runner:

- **Stopping a running program:** there is no Stop button yet. A program that loops forever keeps running until you quit the IDE.
- **Multi-file editing and IDE tooling:** there is no project sidebar, autocomplete, go-to-definition, inline diagnostics (`elang lsp`), or step debugger.

When you outgrow `elang ide`, install the VS Code / Cursor extension in `echo-syntax-highlighter/` from a repository clone—it starts `elang lsp` automatically for live diagnostics, builtin hover, go-to-definition, completion, and signature help.

## Tkinter setup and troubleshooting

`elang ide` uses Python's standard `tkinter` GUI toolkit. Official Python installers on macOS and Windows include it by default, but some package-manager builds package Tk separately.

If `elang ide` fails with `ModuleNotFoundError: No module named '_tkinter'`:

- **macOS (Homebrew Python):** install the `python-tk` formula matching your Python version, then reinstall or recreate your `pipx` environment if needed:

  ```bash
  brew install python-tk@3.13
  ```

  (Replace `3.13` with the `major.minor` version shown by `python3 --version`.)

- **Ubuntu / Debian:**

  ```bash
  sudo apt install python3-tk
  ```

- **Fedora:**

  ```bash
  sudo dnf install python3-tkinter
  ```

- **Headless / SSH sessions:** `elang ide` needs a local graphical display; over SSH without display forwarding, use `elang file.echo` and `elang check file.echo` from the terminal instead.

## Related

- [Quick Start](/getting-started/quick-start)
- [Lesson 1 — Your first program](/learn/first-program)
- [Installation](/getting-started/installation)
- [CLI and Execution Model](/reference/cli-and-execution-model#desktop-ide)
