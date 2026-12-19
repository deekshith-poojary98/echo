# Files and OS

Standalone calls and method form on values where noted. Variadic builtins (`say`, `eprint`, `format`, `pathJoin`) do not take keyword arguments. Other builtins accept kwargs by parameter name, same as user `fn`s.

Bare builtin names are function values (0.7.3). Host-denied builtins are still values; **calling** them still aborts.

This page is part of the [Library index](/library/index).


---

### `args`

**Signature:** `args()`

**Forms:** standalone

**Parameters:** `args()`

**Returns:** Returns the program argument list as `str` values. Does not include the source path or interpreter flags such as `--plain`.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
import args from "std/os";
foreach flag: str in args() {
    say(flag);
}
```
```bash
echo app.echo --plain -- input.txt --verbose
```


---

### `env`

Also documents: `envOr`.

**Signature:** `env(name) · envOr(name, fallback)`

**Forms:** standalone

**Parameters:** `env(name)`, `envOr(name, fallback)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** `env` returns the named environment variable or aborts if it is unset. An empty value counts as set. `envOr` returns `fallback` when the name is unset.

**Example:**

```echo
import env from "std/os";
import envOr from "std/os";
home: str = env("HOME");
city: str = envOr("CITY", "unknown");
```

**See also:** [`envOr`](#envOr)


---

### `readFile`

Also documents: `readFileOr`, `writeFile`.

**Signature:** `readFile(path) · readFileOr(path, fallback) · writeFile(path, contents)`

**Forms:** standalone · method

**Parameters:** `readFile(path)`, `readFileOr(path, fallback)`, `writeFile(path, contents)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** UTF-8 text only. Relative paths use the process working directory. Missing files, permission errors, and invalid UTF-8 abort `readFile`. `readFileOr` returns `fallback` for those expected read failures (including a directory path). The playground host denies both; a non-string path is a type error.

**Example:**

```echo check
import readFile from "std/fs";
import readFileOr from "std/fs";
import writeFile from "std/fs";
text: str = readFile("notes.txt");
maybe: str = readFileOr("notes.txt", "");
writeFile("out.txt", text);
```

**See also:** [`readFileOr`](#readFileOr), [`writeFile`](#writeFile)


---

### `fileExists`

**Signature:** `fileExists(path)`

**Forms:** standalone · method

**Parameters:** `fileExists(path)`

**Returns:** Returns `true` when `path` is an existing file. Missing paths and directories are `false`. Does not abort when the file is missing. A host that denies files (playground) still aborts.

**Aborts:** Does not abort for soft failures described in Notes; host denial may still abort.

**Example:**

```echo
import readFile from "std/fs";
import fileExists from "std/fs";
if fileExists("notes.txt") {
    say(readFile("notes.txt"));
}
```


---

### `cwd`

**Signature:** `cwd()`

**Forms:** standalone

**Parameters:** `cwd()`

**Returns:** Returns the host working directory as a string. Relative file paths resolve against this directory. Takes no arguments.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
import cwd from "std/fs";
say(cwd());
```


---

### `exit`

**Signature:** `exit(code)`

**Forms:** standalone

**Parameters:** `exit(code)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Stops the program. `code` must be an integer (`bool` is a type error). The process returns that code. Success and failure both print nothing extra; earlier `say` output is kept.

**Example:**

```echo check
import fileExists from "std/fs";
if !fileExists("notes.txt") {
    say("missing notes");
    exit(1);
}
```


---

### `isDir`

**Signature:** `isDir(path)`

**Forms:** standalone · method

**Parameters:** `isDir(path)`

**Returns:** Returns `true` when `path` is an existing directory. Missing paths and files are `false`. A host that denies files still aborts.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
import isDir from "std/fs";
say(isDir("out"));
```


---

### `listFiles`

**Signature:** `listFiles(path)`

**Forms:** standalone · method

**Parameters:** `listFiles(path)`

**Returns:** Returns a sorted list of names in that directory, including files and subdirectories. Missing paths and non-directories abort. The playground host denies this.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
import listFiles from "std/fs";
foreach name: str in listFiles(".") {
    say(name);
}
```


---

### `mkdir`

**Signature:** `mkdir(path)`

**Forms:** standalone · method

**Parameters:** `mkdir(path)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Creates the leaf directory only. Does not create missing parents. Existing directories and a file in the way abort. The playground host denies this.

**Example:**

```echo check
import mkdir from "std/fs";
mkdir("out");
```


---

### `mkdirAll`

**Signature:** `mkdirAll(path)`

**Forms:** standalone · method

**Parameters:** `mkdirAll(path)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Creates the directory and any missing parents (`mkdir -p`). An existing directory is a no-op success. A file in the way aborts. The playground host denies this.

**Example:**

```echo check
import mkdirAll from "std/fs";
mkdirAll("out/nested/deep");
```


---

### `removeFile`

**Signature:** `removeFile(path)`

**Forms:** standalone · method

**Parameters:** `removeFile(path)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Deletes a file. Missing paths and directories abort. The playground host denies this.

**Example:**

```echo check
import removeFile from "std/fs";
removeFile("scratch.txt");
```


---

### `removeTree`

**Signature:** `removeTree(path)`

**Forms:** standalone · method

**Parameters:** `removeTree(path)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Deletes a file or an entire directory tree. Missing paths abort. The playground host denies this.

**Example:**

```echo check
import removeTree from "std/fs";
removeTree("out");
```


---

### `copyFile`

**Signature:** `copyFile(src, dest)`

**Forms:** standalone · method

**Parameters:** `copyFile(src, dest)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Copies a file as bytes. Not a directory copy. Missing source and missing dest parent abort. Existing dest files are overwritten; dest directories abort. The playground host denies this.

**Example:**

```echo check
import copyFile from "std/fs";
copyFile("src.bin", "dest.bin");
```


---

### `pathJoin`

**Signature:** `pathJoin(...)`

**Forms:** standalone (variadic; no keyword arguments)

**Parameters:** `pathJoin(...)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Joins 2+ string parts with pathlib (not string concat). Variadic like `say`. No keyword arguments. Does not need file access, so the playground keeps it.

**Example:**

```echo
import pathJoin from "std/fs";
say(pathJoin("a", "b", "c"));
```


---

### `run`

**Signature:** `run(command, args)`

**Forms:** standalone

**Parameters:** `run(command, args)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Runs `command` with a list of string arguments. Empty `args` is allowed. Does not use a shell. Returns a hash `{ "code": int, "stdout": str, "stderr": str }`. A non-zero process code is returned, not raised. Missing executables abort. The playground host denies this (`allow_run=False`). Also `import run from "std/os"` (**2.1.6**).

**Example:**

```echo check
import run from "std/os";
proc: hash = run("true", []);
say(proc["code"]);
```
