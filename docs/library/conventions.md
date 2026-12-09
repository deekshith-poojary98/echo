# Library conventions

Shared rules for prelude builtins. Member pages link here from the [Library index](/library/index).

## Notes

- Kwargs: all builtins except the variadics `say`, `eprint`, `format`, `pathJoin` (and note `pathJoin` is also variadic).
- Standalone collection calls use `items:` for the collection (`find`, `countOf`, `map`, `filter`, `reduce`, `forEach`, `flatMap`, `flatten`, `some`, `every`, `findIndex`, `unique`, `chunk`, `partition`, `mapValues`). `zip` uses `left:` / `right:`. `rangeList` / `rangeListInclusive` use `start:` / `end:`. `chunk` also uses `size:`. `partition` also uses `f:`.
- Conversions (`asInt`, `asIntOr`, `asFloat`, `asFloatOr`, `asBool`, `asString`, `type`) work standalone and as methods.
- Mutating list/hash methods interact with `watch` and `use mut`.
- `clone()` is deep for lists, hashes, and class instances (0.9.3).
- Named `format()` placeholders use a trailing hash (0.9.4).

## Common mistakes

- Keyword args on variadic builtins (`say`, `eprint`, `format`, `pathJoin`)
- Non-string keys for hash index / hash methods
- `pull()` on an empty list
- More than one comparator to `order()`
- Expecting `filter` / `partition` / `some` / `every` / `findIndex` to keep truthy `1` (need `bool`)
- `reduce` without `init`, or a non-binary callback
- `forEach` with a non-unary callback, or expecting a list return
- `flatMap` callback that does not return a list, or expecting multi-level flatten
- `flatten` with a non-list top-level element, or expecting multi-level flatten
- Treating `findIndex(f)` as `find(value)`
- Treating unequal `zip` lengths as an error, or `unique` equating `true` and `1`
- `chunk` with `size` `0`, `bool`, or float
- Treating `rangeList(0, 5)` as inclusive (use `rangeListInclusive` or `0..5`)
- Expecting hash `filter` / `mapValues` to mutate

## See also

- [Library index](/library/index)
- [Language reference](/reference/language-reference)
