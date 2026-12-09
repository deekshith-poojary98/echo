# std/fs

File and path helpers. Host-denied in the playground.

Import with `import name from "std/fs";`. Module resolution rules: [Module semantics](/module-semantics).

Behavioral detail for each export lives with the prelude member (same implementation for peeled families).

## Exports

| Export | Reference |
| --- | --- |
| `readFile` | [`readFile`](/library/fs-os#readFile) |
| `readFileOr` | [`readFileOr`](/library/fs-os#readFileOr) |
| `writeFile` | [`writeFile`](/library/fs-os#writeFile) |
| `fileExists` | [`fileExists`](/library/fs-os#fileExists) |
| `isDir` | [`isDir`](/library/fs-os#isDir) |
| `listFiles` | [`listFiles`](/library/fs-os#listFiles) |
| `mkdir` | [`mkdir`](/library/fs-os#mkdir) |
| `mkdirAll` | [`mkdirAll`](/library/fs-os#mkdirAll) |
| `removeFile` | [`removeFile`](/library/fs-os#removeFile) |
| `removeTree` | [`removeTree`](/library/fs-os#removeTree) |
| `copyFile` | [`copyFile`](/library/fs-os#copyFile) |
| `pathJoin` | [`pathJoin`](/library/fs-os#pathJoin) |
| `cwd` | [`cwd`](/library/fs-os#cwd) |

## Example

```echo
import readFile from "std/fs";

// see linked member docs for readFile
```

## See also

- [Std inventory](/reference/std-inventory)
- [Library index](/library/index)
