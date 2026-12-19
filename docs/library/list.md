# Lists

Standalone calls and method form on values where noted. Variadic builtins (`say`, `eprint`, `format`, `pathJoin`) do not take keyword arguments. Other builtins accept kwargs by parameter name, same as user `fn`s.

Bare builtin names are function values (0.7.3). Host-denied builtins are still values; **calling** them still aborts.

This page is part of the [Library index](/library/index).


---

### `push`

**Signature:** `push(value)`

**Forms:** standalone · method

**Parameters:** `push(value)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Appends `value` to the end of the list. Mutates the list in place.

**Example:**

```echo
nums: list = [1, 2];
nums.push(3);
say(nums);    // [1, 2, 3]
```


---

### `insertAt`

**Signature:** `insertAt(index, value)`

**Forms:** standalone · method

**Parameters:** `insertAt(index, value)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Inserts `value` at the given `index`, shifting subsequent elements right. Valid indexes are `0` through `list.length()`.

**Example:**

```echo
nums: list = [1, 3];
nums.insertAt(1, 2);
say(nums);    // [1, 2, 3]
```


---

### `pull`

**Signature:** `pull([index])`

**Forms:** standalone · method

**Parameters:** `pull([index])`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Removes and returns the element at `index`. If `index` is omitted, removes and returns the last element. Raises an error if the list is empty.

**Example:**

```echo
nums: list = [1, 2, 3];
last: int = nums.pull();
say(last);    // 3
say(nums);    // [1, 2]

first: int = nums.pull(0);
say(first);   // 1
```


---

### `removeValue`

**Signature:** `removeValue(value)`

**Forms:** standalone · method

**Parameters:** `removeValue(value)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Removes the first occurrence of `value` from the list. Does nothing if `value` is not found.

**Example:**

```echo
items: list = [1, 2, 3, 2];
items.removeValue(2);
say(items);    // [1, 3, 2]
```


---

### `empty`

**Signature:** `empty()`

**Forms:** standalone · method

**Parameters:** `empty()`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Removes all elements from the list, leaving it empty. Mutates in place.

**Example:**

```echo
nums: list = [1, 2, 3];
nums.empty();
say(nums);    // []
```


---

### `find`

**Signature:** `find(value)`

**Forms:** standalone · method

**Parameters:** `find(value)`

**Returns:** Returns the index of the first occurrence of `value` in the list, or `-1` if the value is not found.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Standalone keyword form:

**Example:**

```echo
nums: list = [10, 20, 30];
say(nums.find(20));    // 1
say(nums.find(99));    // -1
```
```echo
nums: list = [10, 20, 30];
say(find(items: nums, value: 20));    // 1
```


---

### `countOf`

**Signature:** `countOf(value)`

**Forms:** standalone · method

**Parameters:** `countOf(value)`

**Returns:** Returns the number of times `value` appears in the list.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Standalone keyword form:

**Example:**

```echo
items: list = [1, 2, 1, 3, 1];
say(items.countOf(1));    // 3
```
```echo
items: list = [1, 2, 1, 3, 1];
say(countOf(items: items, value: 1));    // 3
```


---

### `order`

**Signature:** `order([comparator])`

**Forms:** standalone · method

**Parameters:** `order([comparator])`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Sorts the list **in place** in ascending order by default. Optionally accepts a comparator function that takes two arguments and returns a negative `int` (first before second), `0` (equal), or positive `int` (first after second). Pass a function value, a lambda, or a function name string.

**Example:**

```echo
nums: list = [3, 1, 2];
nums.order();
say(nums);    // [1, 2, 3]
```
```echo
fn descending(a: int, b: int) -> int {
    return b - a;
}

nums: list = [3, 1, 2];
nums.order(descending);
say(nums);    // [3, 2, 1]
```


---

### `map`

**Signature:** `map(f)`

**Forms:** standalone · method

**Parameters:** `map(f)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Applies function value `f` to each element and returns a **new** list of results. `f` must take one argument. Does not mutate the input. Empty list returns `[]`. A callback that aborts aborts the call.

Standalone keyword form:

**Example:**

```echo
fn double(x: int) -> int {
    return x * 2;
}

nums: list = [1, 2, 3];
say(nums.map(double));    // [2, 4, 6]
say(map(nums, fn(x: int) -> int { return x + 1; }));    // [2, 3, 4]
```
```echo
fn double(x: int) -> int {
    return x * 2;
}
nums: list = [1, 2, 3];
say(map(items: nums, f: double));
```


---

### `filter`

**Signature:** `filter(f)`

**Forms:** standalone · method

**Parameters:** `filter(f)`

**Returns:** Returns a **new** list of elements, or a **new** hash of entries, for which `f` returns `true`. `f` must take one argument and return `bool` — `1` is a type error, not a kept element. On a hash, `f` receives each **value** (keys stay the same). Dispatches on the receiver / first argument: `list` or `hash`. Does not mutate the input. Empty list returns `[]`; empty hash returns `{}`. A callback that aborts aborts the call. Hash results preserve insertion order.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Standalone keyword form:

**Example:**

```echo
fn even(x: int) -> bool {
    return x % 2 == 0;
}

nums: list = [1, 2, 3, 4];
say(nums.filter(even));    // [2, 4]
say(filter(nums, fn(x: int) -> bool { return x > 2; }));    // [3, 4]

scores: hash = { a: 1, b: 2 };
say(scores.filter(even));    // {"b": 2}
say(filter(scores, even));
```
```echo
fn even(x: int) -> bool {
    return x % 2 == 0;
}
nums: list = [1, 2, 3, 4];
scores: hash = { a: 1, b: 2 };
say(filter(items: nums, f: even));
say(filter(items: scores, f: even));
```


---

### `reduce`

**Signature:** `reduce(init, f)`

**Forms:** standalone · method

**Parameters:** `reduce(init, f)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Folds binary function value `f` over the list, starting from required `init`, and returns the accumulated value. `f` must take exactly two arguments `(accumulator, element)`. Does not mutate the input. Empty list returns `init` and does not call `f`. A callback that aborts aborts the call. Each callback result must match `init`'s type.

Standalone keyword form:

**Example:**

```echo
fn add(acc: int, x: int) -> int {
    return acc + x;
}

nums: list = [1, 2, 3];
say(nums.reduce(0, add));    // 6
say(reduce(["a", "b"], "", fn(acc: str, item: str) -> str { return acc + item; }));    // ab
```
```echo
fn add(acc: int, x: int) -> int {
    return acc + x;
}
nums: list = [1, 2, 3];
say(reduce(items: nums, init: 0, f: add));
```


---

### `forEach`

**Signature:** `forEach(f)`

**Forms:** standalone · method

**Parameters:** `forEach(f)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Calls unary function value `f` on each element and discards the return value. Returns `null`. Does not mutate the input. Empty list does not call `f` and returns `null`. A callback that aborts aborts the call.

Standalone keyword form:

**Example:**

```echo
seen: list = [];
fn collect(x: int) {
    use mut seen;
    seen.push(x);
}

nums: list = [1, 2, 3];
say(nums.forEach(collect));    // null
say(seen);                     // [1, 2, 3]
say(forEach(nums, fn(x: int) { say(x); }));    // prints 1 2 3, then null
```
```echo
seen: list = [];
fn collect(x: int) {
    use mut seen;
    seen.push(x);
}
nums: list = [1, 2, 3];
say(forEach(items: nums, f: collect));
```


---

### `flatMap`

**Signature:** `flatMap(f)`

**Forms:** standalone · method

**Parameters:** `flatMap(f)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Applies unary function value `f` to each element. `f` must return a `list`. Concatenates those lists **one** level into a **new** list. Nested lists inside a callback result stay nested. Does not mutate the input. Empty list returns `[]`. A callback that aborts aborts the call.

Standalone keyword form:

**Example:**

```echo
fn wrap(x: int) -> list {
    return [x, x];
}

nums: list = [1, 2];
say(nums.flatMap(wrap));    // [1, 1, 2, 2]
say(flatMap([[1, 2], [3], []], fn(xs: list) -> list { return xs; }));    // [1, 2, 3]
```
```echo
fn wrap(x: int) -> list {
    return [x, x];
}
nums: list = [1, 2];
say(flatMap(items: nums, f: wrap));
```


---

### `some`

**Signature:** `some(f)`

**Forms:** standalone · method

**Parameters:** `some(f)`

**Returns:** Returns `true` if unary `f` returns `true` for any element. `f` must take one argument and return `bool` — `1` is a type error. Empty list is `false`. Stops on the first `true`. Does not mutate the input. A callback that aborts aborts the call.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Standalone keyword form:

**Example:**

```echo
fn even(x: int) -> bool {
    return x % 2 == 0;
}

nums: list = [1, 2, 3];
say(nums.some(even));    // true
say(some(nums, fn(x: int) -> bool { return x > 10; }));    // false
```
```echo
fn even(x: int) -> bool {
    return x % 2 == 0;
}
nums: list = [1, 2, 3];
say(some(items: nums, f: even));
```


---

### `every`

**Signature:** `every(f)`

**Forms:** standalone · method

**Parameters:** `every(f)`

**Returns:** Returns `true` if unary `f` returns `true` for every element. `f` must take one argument and return `bool` — `1` is a type error. Empty list is `true`. Stops on the first `false`. Does not mutate the input. A callback that aborts aborts the call.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Standalone keyword form:

**Example:**

```echo
fn positive(x: int) -> bool {
    return x > 0;
}

nums: list = [1, 2, 3];
say(nums.every(positive));    // true
say(every(nums, fn(x: int) -> bool { return x % 2 == 0; }));    // false
```
```echo
fn positive(x: int) -> bool {
    return x > 0;
}
nums: list = [1, 2, 3];
say(every(items: nums, f: positive));
```


---

### `findIndex`

**Signature:** `findIndex(f)`

**Forms:** standalone · method

**Parameters:** `findIndex(f)`

**Returns:** Returns the first index where unary `f` returns `true`, or `-1` if none match. `f` must take one argument and return `bool` — `1` is a type error. Empty list is `-1`. Stops on the first `true`. Does not mutate the input. A callback that aborts aborts the call. Distinct from `find(value)`, which still searches by value.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Standalone keyword form:

**Example:**

```echo
fn even(x: int) -> bool {
    return x % 2 == 0;
}

nums: list = [1, 2, 3];
say(nums.findIndex(even));    // 1
say(findIndex(nums, fn(x: int) -> bool { return x == 9; }));    // -1
say(nums.find(2));    // 1
```
```echo
fn even(x: int) -> bool {
    return x % 2 == 0;
}
nums: list = [1, 2, 3];
say(findIndex(items: nums, f: even));
```


---

### `zip`

**Signature:** `zip(right)`

**Forms:** standalone · method

**Parameters:** `zip(right)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Pairs this list with `right` into a **new** list of 2-element lists `[left[i], right[i]]`. Length is `min(len(left), len(right))` — unequal lengths are not an error. Empty either side returns `[]`. Does not mutate the inputs. List only. No N-way zip and no zipper callback.

Standalone keyword form:

**Example:**

```echo
left: list = [1, 2, 3];
right: list = [10, 20];
say(left.zip(right));    // [[1, 10], [2, 20]]
say(zip([1], []));       // []
```
```echo
left: list = [1, 2, 3];
right: list = [10, 20];
say(zip(left: left, right: right));
```


---

### `unique`

**Signature:** `unique()`

**Forms:** standalone · method

**Parameters:** `unique()`

**Returns:** Returns a **new** list of first occurrences in original order, using Echo `==` (`true` is not `1`). Empty list returns `[]`. Does not mutate the input. List only.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Standalone keyword form:

**Example:**

```echo
nums: list = [1, 2, 1, 3, 2];
say(nums.unique());    // [1, 2, 3]
say(unique([true, 1, true, 1]));    // [true, 1]
```
```echo
nums: list = [1, 2, 1, 3, 2];
say(unique(items: nums));
```


---

### `chunk`

**Signature:** `chunk(size)`

**Forms:** standalone · method

**Parameters:** `chunk(size)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Splits this list into a **new** list of lists of length `size`. The last chunk may be shorter. `size` must be an `int` `>= 1`. Empty list returns `[]`. Does not mutate the input. List only.

Standalone keyword form:

**Example:**

```echo
nums: list = [1, 2, 3, 4, 5];
say(nums.chunk(2));    // [[1, 2], [3, 4], [5]]
say(chunk([], 3));     // []
```
```echo
nums: list = [1, 2, 3, 4, 5];
say(chunk(items: nums, size: 2));
```


---

### `flatten`

**Signature:** `flatten()`

**Forms:** standalone · method

**Parameters:** `flatten()`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Concatenates **one** level of nested lists into a **new** list. Empty list returns `[]`. A top-level element that is not a list is a type error (**E2846**). Does not mutate the input. List only.

Standalone keyword form:

**Example:**

```echo
nums: list = [[1, 2], [3], []];
say(nums.flatten());    // [1, 2, 3]
say(flatten([[[1]], [2]]));    // [[1], 2]
```
```echo
nums: list = [[1, 2], [3], []];
say(flatten(items: nums));
```


---

### `partition`

**Signature:** `partition(f)`

**Forms:** standalone · method

**Parameters:** `partition(f)`

**Returns:** Returns a **new** two-element list `[matches, rest]`. Unary `f` must return `bool` (`true` keeps the element in `matches`; `1` is not kept). Empty list returns `[[], []]`. A callback that aborts aborts the whole call. Does not mutate the input. List only.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Standalone keyword form:

**Example:**

```echo
nums: list = [1, 2, 3, 4];
say(nums.partition(fn(x: int) -> bool { return x % 2 == 0; }));    // [[2, 4], [1, 3]]
```
```echo
fn even(x: int) -> bool {
    return x % 2 == 0;
}
nums: list = [1, 2, 3, 4];
say(partition(items: nums, f: even));
```


---

### `rangeList`

**Signature:** `rangeList(start, end)`

**Forms:** standalone

**Parameters:** `rangeList(start, end)`

**Returns:** Returns a **new** `list` of `int` with the same values as `for i in start...end` (exclusive end, step `1`). Empty when that loop would not iterate (`rangeList(0, 0)` is `[]`). Same value as the range expression `start...end`. Method form is not required.

**Aborts:** More than 10,000,000 elements (**E2843**), plus host denial.

**Notes:** The list is built eagerly, so the length is capped at 10,000,000 elements. Use `for i in start...end` to walk a larger range without building a list. Standalone keyword form:

**Example:**

```echo
say(rangeList(0, 5));    // [0, 1, 2, 3, 4]
say(rangeList(5, 3));    // []
```
```echo
say(rangeList(start: 0, end: 5));
```


---

### `rangeListInclusive`

**Signature:** `rangeListInclusive(start, end)`

**Forms:** standalone

**Parameters:** `rangeListInclusive(start, end)`

**Returns:** See Notes.

**Aborts:** More than 10,000,000 elements (**E2843**), plus host denial.

**Notes:** The list is built eagerly, so the length is capped at 10,000,000 elements. Use `for i in start...end` to walk a larger range without building a list. Same as `rangeList`, but matches `for i in start..end` (inclusive end). `rangeListInclusive(0, 0)` is `[0]`. Empty when `start > end` with step `1`.

Standalone keyword form:

**Example:**

```echo
say(rangeListInclusive(0, 5));    // [0, 1, 2, 3, 4, 5]
say(rangeListInclusive(0, 0));    // [0]
```
```echo
say(rangeListInclusive(start: 0, end: 5));
```


---

### `clone`

**Signature:** `clone()`

**Forms:** standalone · method

**Parameters:** `clone()`

**Returns:** Returns a **deep** copy of the list. Nested lists and hashes are copied recursively; the clone does not share nested structure with the original.

**Aborts:** See Notes for abort conditions (including host denial).

**Example:**

```echo
a: list = [1, 2, 3];
b: list = a.clone();
b.push(4);
say(a);    // [1, 2, 3]
say(b);    // [1, 2, 3, 4]
```


---

### `merge`

**Signature:** `merge(other)`

**Forms:** standalone · method

**Parameters:** `merge(other)`

**Returns:** See Notes.

**Aborts:** See Notes for abort conditions (including host denial).

**Notes:** Extends the list in place by appending all elements from `other` (a list or string).

**Example:**

```echo
a: list = [1, 2];
b: list = [3, 4];
a.merge(b);
say(a);    // [1, 2, 3, 4]
```
