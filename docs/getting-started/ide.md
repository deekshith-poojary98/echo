# Echo IDE

`elang ide` opens a lightweight desktop window for writing and running Echo programs—similar in spirit to Python's IDLE, with no separate editor setup required.

![Echo IDE window](/echo-ide.svg)

## Launching the IDE

Open an empty starter buffer (`say("Hello, Echo!");`):

```bash
elang ide
```

Open an existing file directly (its folder opens in the Explorer):

```bash
elang ide hello.echo
```

Or open a whole folder:

```bash
elang ide path/to/project
```

::: info Subcommand vs file name
The first argument must be the word `ide`. Running `elang ide.echo` executes a file named `ide.echo` instead of opening the desktop window.
:::

## Window layout and editor behavior

- **Toolbar:** the Echo logo and version badge, then **▶ Run** (it turns into a red **■ Stop** while a program runs), **New**, **Open**, **Folder**, and **Save** on the left; hover a button to see its shortcut. A tab above the editor shows the open file name (with a `•` dot when there are unsaved edits).
- **Explorer (left sidebar):**
  - **Open Folder…** (`Cmd+Shift+O`, or the **Folder** button) shows a folder tree. Opening a file with **Open** or `elang ide file.echo` also shows that file's folder.
  - Click a file to open it in the editor, or a folder to expand it. Nested items are indented one level per folder, with faint guide lines down each open folder. Files get icons: the Echo bars mark for `.echo` files, amber bracketed pages for data files (`.json`, `.yaml`, `.toml`, `.csv`), plain pages for the rest, and open/closed folders. Dotfiles and `__pycache__` / `node_modules` are hidden.
  - **+** creates a new file in the selected folder (a name without an extension gets `.echo`); **↻** rescans the folder.
  - The file you are editing stays highlighted. If it has unsaved changes, opening another file asks before discarding them.
  - Arrow keys move through the tree (**→** expands, **←** collapses, **Enter** opens). Toggle the sidebar with **View → Toggle Explorer** (`Cmd+B`) and drag its edge to resize it.
- **Editor pane:**
  - Line numbers in the left gutter, with the active line highlighted.
  - Live syntax highlighting for keywords, types, strings, numbers, comments, builtins, and calls.
  - Indentation uses four spaces, matching `elang fmt`. **Tab** indents to the next four-space stop (or indents every selected line); **Shift+Tab** outdents; **Backspace** inside leading spaces removes one indent level.
  - **Enter** keeps the current indentation and adds a level after `{`. Pressing **Enter** between `{` and `}` puts the closing brace on its own line, and typing `}` on a blank indented line outdents it.
  - Buffers without `import` run straight from memory—you do not have to save first. If your program uses `import`, clicking **Run** prompts to save so Echo can resolve modules relative to the file on disk.
- **OUTPUT pane:**
  - Shows a status indicator (**● Ready**, **● Running… 1.2s**, **● Finished in …s**, **● Exited with code …**, or **● Stopped after …s**) and a **Clear** button.
  - `say(...)` output appears in normal text; `eprint(...)` and Echo error diagnostics appear in red.
  - Output streams in while the program runs, so prompts and progress appear immediately.
  - While a program runs, an input line sits under the output for `ask(...)` and `readLine()`. The empty field shows a gray hint and takes focus when the run starts. Type a line and press **Enter** to send it (it is echoed into the output in blue); press **Ctrl+D** to signal end of input.
  - When a run fails, the offending line is highlighted in the editor with a red dot in the gutter, and the `file:line:column` location in the diagnostic is a link—click it to jump to that spot. Editing the buffer clears the highlight.
  - Drag the divider between the editor and **OUTPUT** to resize either pane. The **▾** button next to **Clear** (or `Cmd+J`, or a click on the **OUTPUT** title) folds the panel down to its header bar, leaving the status badge visible; **▴** brings it back at the same size. Starting a run, or a run that fails, reopens it automatically.
- **Status bar:** displays the file path on the left, cursor position (`Ln …, Col …`), and the installed Echo version on the right.

Each run happens in a separate Python process, so **Stop** can end a program that loops forever or waits on input, and a crashing program cannot take the IDE down with it. Saved files run with their own folder as the working directory, so relative paths such as `readFile("data.txt")` resolve next to the `.echo` file.

## Keyboard shortcuts

The same list is available inside the IDE: **Help → Keyboard Shortcuts** (`F1`). **Help → Documentation** opens this page in your browser.

| Action | macOS | Windows / Linux | Menu |
| --- | --- | --- | --- |
| Run program | `Cmd+R` or `F5` | `Ctrl+R` or `F5` | **Run → Run** |
| Stop program | `Cmd+.` or `Shift+F5` | `Ctrl+.` or `Shift+F5` | **Run → Stop** |
| Clear output | `Cmd+K` | `Ctrl+K` | **Run → Clear Output** |
| New buffer | `Cmd+N` | `Ctrl+N` | **File → New** |
| Open file | `Cmd+O` | `Ctrl+O` | **File → Open File…** |
| Open folder | `Cmd+Shift+O` | `Ctrl+Shift+O` | **File → Open Folder…** |
| Toggle Explorer | `Cmd+B` | `Ctrl+B` | **View → Toggle Explorer** |
| Toggle output panel | `Cmd+J` | `Ctrl+J` | **View → Toggle Output** |
| Show this list in the IDE | `F1` | `F1` | **Help → Keyboard Shortcuts** |
| Save file | `Cmd+S` | `Ctrl+S` | **File → Save** |
| Save As… | — | — | **File → Save As…** |
| Toggle `//` comment | `Cmd+/` | `Ctrl+/` | **Edit → Toggle Comment** |
| Indent / outdent | `Tab` / `Shift+Tab` | `Tab` / `Shift+Tab` | **Edit → Indent / Outdent** |
| Go to line | `Cmd+L` | `Ctrl+L` | **Edit → Go to Line…** |
| Zoom in / out / reset | `Cmd+=` / `Cmd+-` / `Cmd+0` | `Ctrl+=` / `Ctrl+-` / `Ctrl+0` | **View** |
| Quit | `Cmd+Q` | `Ctrl+Q` | **File → Quit** |

If the buffer has unsaved changes, **New**, **Open**, and **Quit** ask for confirmation before discarding edits. Quitting while a program runs stops it.

## What `elang ide` does not do

`elang ide` is intentionally a small, single-file scratchpad and runner:

- **Multi-file editing and IDE tooling:** there are no tabs (one file is open at a time), autocomplete, go-to-definition, inline diagnostics (`elang lsp`), find/replace, or step debugger.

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
