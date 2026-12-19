# Quick Start

Write a file, run it. That is the whole page.

If you are new to programming, prefer [Lesson 1 — Your first program](/learn/first-program) after [Install](/getting-started/installation) or the [Playground](/playground).

## Hello

Create `hello.echo`:

```echo
say("Hello, Echo!");
```

```bash
elang hello.echo
```

Or open the [Echo IDE](/getting-started/ide) and click **Run**:

```bash
elang ide hello.echo
# or empty buffer: elang ide
```

Output:

```text
Hello, Echo!
```

## Rules you hit immediately

- A trailing `;` is optional when a newline ends the instruction. Keep `;` between instructions on the same line, and at the end of a line when the next line starts with `[` or `(`.
- Groups of instructions use `{ }`.
- Spaces at the start of a line are for reading. They are not how Echo groups code (unlike Python).

Either form is valid:

```echo
say("Hello, Echo!")
```

```echo
say("Hello, Echo!");
```

## Related

- [Lesson 1 — Your first program](/learn/first-program)
- [Playground](/playground)
- [Install](/getting-started/installation)
- [Common mistakes](/errors-diagnostics/common-mistakes)
