# Lesson 1 — Your first program

## What are we learning?

You will write one instruction, run it, and see text appear.

A **program** is a list of instructions for the computer.

An **instruction** is one step, like “print this sentence.”

## The smallest useful program

```echo
say("Hello, Echo!");
```

### What each part means

| Piece | Meaning |
| --- | --- |
| `say` | Tell Echo to print something |
| `( ... )` | The thing to print goes inside |
| `"Hello, Echo!"` | Text (words) — always in quotes |
| `;` | End of this instruction |

### Output

```text
Hello, Echo!
```

## How to run it

### In the Playground

1. Open the [Playground](/playground).
2. Wait until the status line shows **Ready.** (on the first load it downloads the Python runtime first, which can take a few seconds).
3. Make sure the editor contains the line above (or choose the **Hello** example).
4. Click **Run** (or press **Cmd+Enter** / **Ctrl+Enter**).
5. Read the **Output** box (on the right on wide screens, or below the editor on narrow screens).

### In the Echo IDE

If you have [installed Echo](/getting-started/installation), you can also open the built-in desktop editor:

```bash
elang ide
```

Type or keep `say("Hello, Echo!");`, click **▶ Run** (or press **Cmd+R** / **Ctrl+R**), and read the **OUTPUT** pane below the editor. See the [Echo IDE guide](/getting-started/ide) for shortcuts and setup.

### In the Terminal

1. Save the line in a file named `hello.echo`.
2. In Terminal, go to that folder.
3. Run:

```bash
elang hello.echo
```

(See [Install Echo](/getting-started/installation) if `elang` is not set up yet.)

## Try it — change the message

Change the text inside the quotes to your name, for example:

```echo
say("Hello, Ada!");
```

Expected output:

```text
Hello, Ada!
```

Run it again. You just changed an Echo program.

## Semicolons are optional at a newline

`say("Hello, Echo!")` runs with or without a trailing `;`. Add `;` when two statements share one line, or before a line that starts with `[` or `(`.

## What you learned

- A program is a list of instructions.
- `say` prints text.
- Text goes in quotes.
- A trailing `;` is optional when a newline ends the instruction.

## Related

- [Choose your path](/start/choose-your-path)
- [Common mistakes](/errors-diagnostics/common-mistakes)
